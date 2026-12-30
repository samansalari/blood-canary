"""Download immutable inputs and run Blood Canary in disposable Linux workers."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from worker import WORKER_SECONDS

UPSTREAM = 'https://github.com/anomalyco/blood'
PIN = '0.0.26'
BUILDER = '48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6'
SHARDS = 8
IMAGE = 'python:3.12-bookworm'


def sources():
    items = dict(line.split() for line in Path('site/sources.tsv').read_text().splitlines())
    if len(items) != 100 or any(not re.fullmatch(r'[\w.-]+/[\w.-]+', k) or not re.fullmatch('[a-f0-9]{40}', v) for k,v in items.items()):
        raise ValueError('invalid pinned cohort')
    return items


def eligible(releases):
    """Stable releases with a Linux x86-64 tarball and a published SHA-256."""
    versions = {}
    for r in releases:
        tag = r['tag_name']
        if r['draft'] or r['prerelease'] or not re.fullmatch(r'v\d+\.\d+\.\d+', tag):
            continue
        for asset in r['assets']:
            if asset['name'] == 'blood-'+tag[1:]+'-linux-x86_64.tar.gz':
                digest = asset.get('digest') or ''
                if re.fullmatch('sha256:[a-f0-9]{64}', digest):
                    versions[tag[1:]] = digest[7:]
    return versions


def plan(releases, completed, force=False):
    versions = eligible(releases)
    ranked = sorted(versions, key=order)
    start = ranked.index(PIN)
    pending = [v for v in ranked[start:] if v not in completed]
    if not pending and force:
        pending = ranked[-1:]
    if not pending:
        return {}
    end = min(ranked.index(pending[0])+1, len(ranked))
    if end < 3:
        raise ValueError('missing comparison releases')
    return {v:versions[v] for v in ranked[end-3:end]}


def order(version):
    return tuple(map(int,version.split('.')))


def git(*args, timeout=120):
    subprocess.run(['git',*map(str,args)],check=True,timeout=timeout)


def download(url, path, limit):
    subprocess.run(['curl','-fsSL','--retry','3','--max-time','120',
                    '--max-filesize',str(limit),url,'-o',path], check=True)


def prepare(tools, versions):
    for v, sha in {**versions, PIN:BUILDER}.items():
        d = tools/v
        d.mkdir()
        tar = tools/'release.tgz'
        download(f'{UPSTREAM}/releases/download/v{v}/blood-{v}-linux-x86_64.tar.gz',tar,600_000_000)
        if hashlib.sha256(tar.read_bytes()).hexdigest() != sha:
            raise ValueError('release checksum mismatch')
        subprocess.run(['tar','xzf',tar,'-C',d], check=True)
        tar.unlink()
    # Locks name official packages by release tag, often not the release under test.
    official = tools/'upstream.git'
    git('init','-q','--bare',official)
    git('-C',official,'fetch','-q','--depth=1',UPSTREAM+'.git','refs/tags/v*:refs/tags/v*',timeout=900)
    git('-C',official,'update-ref','refs/heads/main','refs/tags/v'+max(versions,key=order))
    git('-C',official,'symbolic-ref','HEAD','refs/heads/main')
    subprocess.run([tools/PIN/'blood','build','-o',tools/'canary'],check=True)
    subprocess.run(['docker','pull',IMAGE],check=True,stdout=subprocess.DEVNULL)


COMMIT = '[0-9a-f]{40}'


def mirror_entry(url, sha, ref):
    place = re.fullmatch(r'https://([\w.-]+)/([\w.:-]+(?:/[\w.:-]+)*)',url)
    if not (place and '..' not in url and re.fullmatch(COMMIT,sha)
            and (ref=='-' or re.fullmatch(r'refs/tags/[\w.-]+',ref))):
        raise ValueError('bad mirror manifest')
    return place[1], place[2]


def member_entry(member, url, sha, path):
    if not (all(re.fullmatch(r'[\w-]+(/[\w.-]+)*',x) and '..' not in x for x in (member,path))
            and re.fullmatch(r'https://github.com/[\w.-]+/[\w.-]+',url) and re.fullmatch(COMMIT,sha)):
        raise ValueError('bad member manifest')


def manifest(name, check, repo=None):
    """Lines of a reviewed list for one pinned project. Every line is validated, wanted or not."""
    cohort = sources()
    for line in Path('automation/'+name).read_text().splitlines():
        owner, *fields = line.split('\t')
        if owner not in cohort:
            raise ValueError('bad '+name)
        check(*fields)
        if owner==repo:
            yield fields


def mirrors(directory, repo):
    """Reviewed third-party pins as bare repositories under <host>/<path>, for the worker to serve.

    Network access is restricted to this reviewed list, never URLs from archives.
    """
    hosts = set()
    for url, sha, ref in manifest('mirrors.tsv',mirror_entry,repo):
        host, path = mirror_entry(url,sha,ref)
        d = directory/host/path
        try:
            if not d.exists():
                git('init','--bare','-q',d)
                git('-C',d,'symbolic-ref','HEAD','refs/heads/main')
            git('-C',d,'fetch','-q','--depth=1',url,sha,timeout=45)
            git('-C',d,'update-ref','refs/heads/main' if ref=='-' else ref,sha)
            if ref!='-' and subprocess.run(['git','-C',d,'rev-parse','-q','--verify','refs/heads/main'],capture_output=True).returncode:
                git('-C',d,'update-ref','refs/heads/main',sha)
        except subprocess.SubprocessError:
            print('Mirror unavailable',repo,sha,flush=True)
            continue
        hosts.add(host)
    # The worker answers for these hosts on loopback. Nothing else resolves, the container has no network.
    return [x for host in sorted(hosts) for x in ('--add-host',host+':127.0.0.1')]


def members(directory, scratch, repo):
    """Reviewed workspace members a snapshot leaves out, copied from an immutable commit."""
    listed = []
    for member, url, sha, path in manifest('members.tsv',member_entry,repo):
        source = scratch/sha
        try:
            if not source.exists():
                git('init','--bare','-q',source)
                git('-C',source,'fetch','-q','--depth=1',url,sha,timeout=300)
            tree = subprocess.run(['git','-C',source,'archive','--prefix='+member+'/',sha+':'+path],
                                  check=True,capture_output=True,timeout=60).stdout
            subprocess.run(['tar','-x','-C',directory],input=tree,check=True,timeout=60)
        except subprocess.SubprocessError:
            print('Member unavailable',repo,member,flush=True)
            continue
        listed.append(member)
    (directory/'.restore').write_text('\n'.join(listed))


def worker(tools, repo, commit, versions):
    with tempfile.TemporaryDirectory() as t:
        archive = Path(t)/'source.tgz'
        download(f'https://codeload.github.com/{repo}/tar.gz/{commit}',archive,40_000_000)
        name = 'canary-'+archive.parent.name.lower()
        directory, restored, scratch = Path(t)/'mirrors', Path(t)/'members', Path(t)/'git'
        for d in (directory,restored,scratch):
            d.mkdir()
        hosts = mirrors(directory, repo)
        members(restored, scratch, repo)
        # Port 443 is unprivileged inside this container only, so the mirror needs no capability.
        cmd = ['docker','run','--rm','--name',name,'--network=none','--read-only',
               '--user=1001:1001','--cap-drop=ALL','--security-opt=no-new-privileges',
               '--pids-limit=256','--memory=4g','--cpus=2','--tmpfs=/job:rw,mode=1777,size=3g',
               '--tmpfs=/tmp:rw,mode=1777,size=1g','-e','HOME=/job','-e','TMPDIR=/tmp',
               '--sysctl','net.ipv4.ip_unprivileged_port_start=0',*hosts,
               '-v',f'{directory}:/mirrors:ro','-v',f'{restored}:/members:ro',
               '-v',f'{tools}:/tools:ro','-v',f'{archive}:/source.tgz:ro',
               '-v',f'{Path("automation/worker.py").resolve()}:/worker.py:ro',
               IMAGE,'python','-B','/worker.py',*versions]
        try:
            out = subprocess.run(cmd,timeout=WORKER_SECONDS+120,capture_output=True,text=True,check=True).stdout
        except subprocess.TimeoutExpired as stopped:
            subprocess.run(['docker','rm','-f',name],capture_output=True)
            out = stopped.stdout or ''
            out = out if isinstance(out,str) else out.decode(errors='replace')
        # A stopped container keeps the cells it finished. The rest are missing, never guessed.
        cells = [json.loads(line) for line in out.splitlines() if line.startswith('{')]
        if any('version' not in c for c in cells) or [c['version'] for c in cells]!=versions[:len(cells)]:
            raise ValueError('unusable worker output')
        return cells+[None]*(len(versions)-len(cells))


def brief(cell):
    if not cell:
        return 'missing'
    words = [(cell[m] or {}).get('category','-') for m in ('cold','original','trial')]
    return '/'.join(words)+' '+cell['state']+(' halted:'+cell['failure'] if cell['failure'] else '')


def measure(tools, repos, versions):
    def job(pair):
        repo,sha = pair
        cells = [None]*len(versions)
        for attempt in range(2):
            try:
                cells = worker(tools,repo,sha,versions)
                if all(cells):
                    break
            except (ValueError,OSError,subprocess.SubprocessError,KeyError,TypeError) as e:
                print(repo,type(e).__name__,flush=True)
        print(repo,[brief(c) for c in cells],flush=True)
        return repo,cells
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        return dict(pool.map(job,repos))


def toolbox(versions):
    tools = Path(tempfile.mkdtemp()).resolve()
    tools.chmod(0o755)
    prepare(tools, versions)
    return tools


def unknowns():
    """Projects whose published upgrade trial still has a cell without a compiler verdict."""
    latest = json.loads(Path('site/latest.json').read_text())
    trial = Path('site')/latest['data'].replace('.jsonl','-trial.jsonl')
    return [r['project'] for r in map(json.loads,trial.read_text().splitlines()) if r['exit_code']==2]


def replay(selector, releases):
    """Run chosen pinned projects again on the published compilers and keep every phase.

    Published results are not touched. The artifact belongs to the workflow run that made it.
    """
    cohort = sources()
    known = eligible(releases)
    versions = json.loads(Path('site/latest.json').read_text())['versions']
    versions = {v:known[v] for v in versions}
    names = unknowns() if selector=='unknown' else selector.split(',')
    if not names or any(n not in cohort for n in names):
        raise ValueError('replay accepts pinned projects only')
    results = measure(toolbox(versions),[(n,cohort[n]) for n in names],list(versions))
    record = dict(run=os.getenv('GITHUB_RUN_ID',''),platform='linux-x86_64',versions=list(versions),
                  commits={n:cohort[n] for n in names},cells=results)
    Path('replay.json').write_text(json.dumps(record,indent=1)+'\n')
    lines = ['| Project | Compiler | Cold | Original lock | Upgrade trial | State | Halted |','|---|---|---|---|---|---|---|']
    for name,cells in results.items():
        for version,cell in zip(versions,cells):
            show = lambda m: '{verdict}: {category}'.format(**cell[m]) if cell and cell[m] else 'none'
            lines.append(f"| {name} | {version} | {show('cold')} | {show('original')} | {show('trial')} | "
                         f"{cell['state'] if cell else 'missing'} | {(cell or {}).get('failure') or ''} |")
    text = '\n'.join(lines)+'\n'
    print(text)
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
            out.write(text)


def shard(index, versions):
    results = measure(toolbox(versions),list(sources().items())[index::SHARDS],versions)
    Path(f'part-{index}.json').write_text(json.dumps(results))


if __name__=='__main__':
    if sys.argv[1]=='plan':
        seen = {p.stem for p in Path('site/history').glob('*.jsonl')}
        selected = plan(json.load(sys.stdin),seen,os.getenv('FORCE')=='true')
        print('versions='+json.dumps(selected,separators=(',',':')))
    elif sys.argv[1]=='replay':
        replay(sys.argv[2],json.load(sys.stdin))
    else:
        shard(int(sys.argv[1]),list(json.loads(os.environ['VERSIONS'])))

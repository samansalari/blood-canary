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
import threading
import members

UPSTREAM = 'https://github.com/anomalyco/blood'
PIN = '0.0.26'
BUILDER = '48d8559540831112ae35d5699db990eec5176566eee8e3ac29505fd34e62c1e6'
SHARDS = 8
IMAGE = 'python:3.12-bookworm'
# Bounds for dependencies named by a project's own lock. Beyond them the check stays inconclusive.
MIRRORS = 24
MIRROR_BYTES = 96_000_000
HOSTED = r'https://github\.com/[A-Za-z0-9-]+/[A-Za-z0-9_.-]+'
SANDBOX = ['--network=none','--read-only','--user=1001:1001','--cap-drop=ALL',
           '--security-opt=no-new-privileges','--pids-limit=256','--memory=6g','--cpus=2',
           '--tmpfs=/job:rw,mode=1777,size=4g','--tmpfs=/tmp:rw,mode=1777,size=2g',
           '-e','HOME=/job','-e','TMPDIR=/tmp']
# Data only: one protocol, no credentials, no prompts, checked objects, no hooks in a bare target.
GIT = ['git','-c','protocol.allow=never','-c','protocol.https.allow=always','-c','credential.helper=',
       '-c','fetch.fsckObjects=true']
QUIET = dict(os.environ, GIT_TERMINAL_PROMPT='0', GIT_ASKPASS='true')
_lock = threading.Lock()
_fetched = {}
_refs = {}


def sources():
    items = dict(line.split() for line in Path('site/sources.tsv').read_text().splitlines())
    if len(items) != 100 or any(not re.fullmatch(r'[\w.-]+/[\w.-]+', k) or not re.fullmatch('[a-f0-9]{40}', v) for k,v in items.items()):
        raise ValueError('invalid pinned cohort')
    return items


def plan(releases, completed, force=False):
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
    order = sorted(versions, key=lambda s: tuple(map(int,s.split('.'))))
    start = order.index(PIN)
    pending = [v for v in order[start:] if v not in completed]
    if not pending and force:
        pending = order[-1:]
    if not pending:
        return {}
    end = min(order.index(pending[0])+1, len(order))
    if end < 3:
        raise ValueError('missing comparison releases')
    return {v:versions[v] for v in order[end-3:end]}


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
        if v in versions:
            subprocess.run(['git','clone','-q','--bare','--depth=1','--branch','v'+v,
                            UPSTREAM+'.git',d/'upstream.git'],check=True)
    import shutil
    shutil.copy2('canary',tools/'host-canary')
    # Build the worker binary natively inside Linux, including on Apple Silicon.
    subprocess.run(['docker','build','--platform','linux/amd64','-t','blood-canary-builder:local',
                    '-'],input=Path('automation/Dockerfile').read_bytes(),check=True)
    subprocess.run(['docker','run','--rm','--platform','linux/amd64','--network=none',
                    '-v',f'{Path.cwd()}:/src:ro','-v',f'{tools}:/tools','-w','/tmp/build',
                    'blood-canary-builder:local','sh','-ec',
                    f'cp /src/*.blood .; /tools/{PIN}/blood build -o /tools/canary'],check=True)
    subprocess.run(['docker','pull','--platform','linux/amd64',IMAGE],check=True,stdout=subprocess.DEVNULL)


def releases():
    """Commit of every official release tag, as the official repository states it now."""
    for attempt in range(3):
        try:
            out = subprocess.check_output([*GIT,'ls-remote','--tags',UPSTREAM+'.git','refs/tags/v*'],
                                          text=True,timeout=60,env=QUIET)
            break
        except subprocess.SubprocessError:
            if attempt == 2:
                raise  # without the tags a pinned release would be reported as unpinned
    found = {}
    for line in out.splitlines():
        sha, _, ref = line.partition('\t')
        m = re.fullmatch(r'refs/tags/v(\d+\.\d+\.\d+)(\^\{\})?',ref)
        if m and re.fullmatch('[0-9a-f]{40}',sha) and (m[2] or m[1] not in found):
            found[m[1]] = sha  # a peeled line gives the commit behind an annotated tag
    return found


def facts(text):
    """Validated output of `canary inputs`. It comes from a container that read untrusted files."""
    if len(text) > 200_000:
        raise ValueError('oversized inputs')
    raw = json.loads(text)
    part = r'(?!\.\.?(?:/|$))[A-Za-z0-9_.][A-Za-z0-9_.-]*'  # a name, never `.`, `..` or an option
    path = f'{part}(/{part})*'
    wanted = []
    for m in raw['mirrors'][:64]:
        url, sha, ref = m['url'], m['commit'], m['ref']
        if (isinstance(url,str) and len(url) <= 200 and re.fullmatch('[0-9a-f]{40}',sha)
                and (ref == '' or (re.fullmatch(r'refs/(tags|heads)/[\w./-]{1,100}',ref) and '..' not in ref))):
            wanted.append((url,sha,ref))
    named = [m.removeprefix('./') if isinstance(m,str) else '' for m in raw['absent'][:64]]
    absent = [m for m in named if re.fullmatch(path,m) and '..' not in m]
    pin = raw['toolchain'] if re.fullmatch(r'\d+\.\d+\.\d+',raw['toolchain']) else ''
    return dict(mirrors=wanted, absent=absent, toolchain=pin, patches=raw['patches'] is True,
                dropped=bool(raw.get('incomplete')) or len(raw['absent']) != len(absent))


def inspect(tools, archive, name):
    """What the checkout declares, read by the Blood CLI inside the sandbox. None when unreadable."""
    cmd = ['docker','run','--rm','--name',name+'-inputs',*SANDBOX,
           '-v',f'{tools}:/tools:ro','-v',f'{archive}:/source.tgz:ro',
           '-v',f'{Path("automation/worker.py").resolve()}:/worker.py:ro',
           '-v',f'{Path("automation/members.py").resolve()}:/members.py:ro',
           IMAGE,'python','-B','/worker.py','--inputs']
    try:
        p = subprocess.run(cmd,timeout=120,capture_output=True,text=True,check=True)
        return facts(p.stdout)
    except subprocess.TimeoutExpired:
        subprocess.run(['docker','rm','-f',name+'-inputs'],capture_output=True)
    except (ValueError,KeyError,TypeError,subprocess.SubprocessError):
        pass
    return None


# Run the file-size limit in a separate interpreter. preexec_fn can deadlock
# after fork in a multithreaded parent.
LIMITED_GIT = [sys.executable, '-I', '-c',
               'import os,resource,sys; n=int(sys.argv[1]); '
               'resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); os.execvp(sys.argv[2],sys.argv[2:])']


def fetch(store, url, sha, key):
    """Download one commit once per shard into `store`. Returns why it is unavailable, or None."""
    with _lock:
        if (store,url,sha) in _fetched:
            return _fetched[store,url,sha]
        repo, why = store/(key+'.git'), None
        try:
            if not repo.exists():
                subprocess.run(['git','init','--bare','-q','--template=',repo],check=True)
                subprocess.run(['git','-C',repo,'config','uploadpack.allowAnySHA1InWant','true'],check=True)
            subprocess.run([*LIMITED_GIT,str(MIRROR_BYTES),*GIT,'-C',repo,'fetch','-q','--depth=1','--no-tags','--no-recurse-submodules',url,sha],
                           check=True,timeout=90,env=QUIET,capture_output=True,text=True)
            got = subprocess.check_output(['git','-C',repo,'rev-parse','--verify','-q',sha+'^{commit}'],text=True)
            if got.strip() != sha:
                why = 'unavailable'
        except subprocess.TimeoutExpired:
            why = 'timeout'
        except subprocess.CalledProcessError as e:
            # Git reports a pack cut off by the size limit as a failed index-pack.
            cut = 'index-pack' in (e.stderr or '') and 'fsck' not in e.stderr
            why = 'too-large' if cut or e.returncode < 0 else 'unavailable'
        _fetched[store,url,sha] = why
        return why


def confirmed(url, ref, sha):
    """Whether the remote still names `sha` by tag `ref`. A moved tag cannot be reproduced from a lock."""
    with _lock:
        if (url,ref) not in _refs:
            try:
                out = subprocess.check_output([*GIT,'ls-remote',url,ref,ref+'^{}'],text=True,timeout=45,env=QUIET)
                _refs[url,ref] = {line.split('\t')[0] for line in out.splitlines()}
            except subprocess.SubprocessError:
                _refs[url,ref] = set()
        return sha in _refs[url,ref]


def official(url):
    return url.lower().removesuffix('.git') == UPSTREAM


def mirrors(directory, repo, tools, store, locked=()):
    """Bare repositories the offline package manager may read, and a record of each one.

    Reviewed entries come first. The rest are the revisions the project's own lock pins, taken
    as data from GitHub and bounded in number, size and time. Nothing from them is executed.
    """
    wanted = []
    for line in Path('automation/mirrors.tsv').read_text().splitlines():
        owner, url, sha, ref = line.split()
        if repo != owner:
            continue
        if not ((re.fullmatch(HOSTED,url)
                 or url == 'https://knot1.tangled.sh/did:plc:uvswugzpidf7go6hapeyoqgn')
                and re.fullmatch('[0-9a-f]{40}',sha)
                and (ref=='-' or re.fullmatch(r'refs/tags/[\w.-]+',ref))):
            raise ValueError('bad mirror manifest')
        wanted.append((url,sha,'' if ref=='-' else ref,'reviewed'))
    held = {(url,sha,ref) for url,sha,ref,_ in wanted}
    wanted += [(*m,'lock') for m in locked if m not in held]
    record, seen, attempted = [], set(), 0
    for url,sha,ref,origin in wanted:
        if (url,sha,ref) in seen:
            continue
        seen.add((url,sha,ref))
        entry = dict(url=url,commit=sha,ref=ref or None,origin=origin)
        record.append(entry)
        if origin=='lock' and (not re.fullmatch(HOSTED,url) or '..' in url):
            entry['status'] = 'host-not-allowed'
            continue
        if origin=='lock' and attempted >= MIRRORS:
            entry['status'] = 'too-many'
            continue
        if origin == "lock":
            attempted += 1
        key = subprocess.check_output([(tools/'host-canary' if (tools/'host-canary').exists() else tools/'canary'),'mirror-key',url],text=True).strip()
        if not re.fullmatch('[a-f0-9]{64}',key):
            raise ValueError('invalid cache key')
        why = fetch(store,url,sha,key)
        # A branch is held at the commit the lock pins. A tag must still name it upstream.
        if not why and ref.startswith('refs/tags/') and origin=='lock' and not confirmed(url,ref,sha):
            why = 'ref-moved'
        if why:
            print('Mirror unavailable',repo,sha,why,flush=True)
            entry['status'] = why
            continue
        # The official repository is reached through the release mirror, so its extra revisions
        # travel separately and the worker adds them to that copy.
        d = directory/('official.git' if official(url) else key+'.git')
        git = ['git','-C',d]
        try:
            subprocess.run(['git','init','--bare','-q','--template=',d],check=True)
            subprocess.run([*git,'fetch','-q','--depth=1','--no-tags',store/(key+'.git'),sha],check=True,timeout=120)
            if official(url):
                subprocess.run([*git,'update-ref',ref or 'refs/canary/'+sha,sha],check=True)
            else:
                subprocess.run([*git,'update-ref','refs/heads/main',sha],check=True)
                subprocess.run([*git,'symbolic-ref','HEAD','refs/heads/main'],check=True)
                if ref:
                    subprocess.run([*git,'update-ref',ref,sha],check=True)
            entry['tree'] = subprocess.check_output([*git,'rev-parse',sha+'^{tree}'],text=True).strip()
            entry['status'] = 'mirrored'
        except subprocess.SubprocessError:
            print('Mirror unavailable',repo,sha,flush=True)
            entry['status'] = 'unavailable'
    return record


def supply(repo, commit, known, tags, folder, store):
    """Stage workspace members the checkout names but does not contain. Returns the staging record.

    A reviewed recipe wins. Otherwise the project's own toolchain pin must name an official
    release, every absent member must be a package at the same path in that release, and the
    checkout must carry no patches. Anything else would be a guess, so nothing is staged.
    """
    if (repo,commit) in members.RECIPES:
        members.stage((repo,commit),folder)
        return dict(status='staged',origin='reviewed',restore='blade' if (repo,commit)==members.BLADE else 'scar')
    if not known or not (known['absent'] or known['dropped']):
        return None
    record = dict(absent=known['absent'],toolchain=known['toolchain'] or None,origin='toolchain-pin')
    sha = tags.get(known['toolchain'])
    if known['dropped']:
        record['status'] = 'unsafe-member-path'
    elif not sha:
        record['status'] = 'no-toolchain-pin'
    elif known['patches']:
        record['status'] = 'patched-checkout'
    else:
        record.update(commit=sha,status=members.official(sha,known['absent'],folder,store))
        if record['status']=='staged':
            record['restore'] = 'official'
    return record


def control(cells, staged):
    """Count a rejection after automatic staging only if the same staged tree passes some compiler.

    Without a pass nothing shows the staged members are the ones the project builds against, and a
    rejection could come from that difference instead of from the project.
    """
    rows = [c for c in cells if c and c['state'].startswith('restored')]
    staged['control'] = 'passed' if any(c['trial']['verdict']=='pass' for c in rows) else 'none'
    if staged['control'] != 'passed':
        for c in rows:
            if c['trial']['verdict']=='fail' or c['state']=='restored-blocked':
                c['trial'] = dict(c['trial'],verdict='error',category='member-unverified')
                c['resolution'] = None


def worker(tools, repo, commit, versions, tags=None, store=None):
    with tempfile.TemporaryDirectory() as t:
        archive = Path(t)/'source.tgz'
        download(f'https://codeload.github.com/{repo}/tar.gz/{commit}',archive,40_000_000)
        name = 'canary-'+archive.parent.name.lower()
        directory = Path(t)/'mirrors'
        directory.mkdir()
        store = store or Path(t)/'store'
        store.mkdir(exist_ok=True)
        known = inspect(tools,archive,name)
        record = mirrors(directory,repo,tools,store,known['mirrors'] if known else ())
        staged = supply(repo,commit,known,tags or {},Path(t),store)
        inputs = []
        if staged and staged['status']=='staged':
            inputs = ['-v',f'{t}/members.tgz:/members.tgz:ro','-e','RESTORE='+staged.pop('restore')]
        cmd = ['docker','run','--rm','--name',name,*SANDBOX,
               '-v',f'{directory}:/mirrors:ro',
               '-v',f'{tools}:/tools:ro','-v',f'{archive}:/source.tgz:ro',
               '-v',f'{Path("automation/worker.py").resolve()}:/worker.py:ro',
               '-v',f'{Path("automation/members.py").resolve()}:/members.py:ro',
               *inputs,IMAGE,'python','-B','/worker.py',*versions]
        try:
            p = subprocess.run(cmd,timeout=1500,capture_output=True,text=True,check=True)
            cells = [json.loads(line) for line in p.stdout.splitlines()]
            if len(cells)!=len(versions):
                raise ValueError('wrong matrix width')
            if staged and staged['status']=='staged' and staged['origin']=='toolchain-pin':
                control(cells,staged)
            # Provenance of what the worker was given, kept beside the verdicts it explains.
            for cell in cells:
                if cell:
                    cell['inputs'] = dict(inspected=known is not None,mirrors=record,members=staged)
            return cells
        except subprocess.TimeoutExpired:
            subprocess.run(['docker','rm','-f',name],capture_output=True)
            raise


def measure_part(index, versions, cohort, stride, tools, tags, store):
    repos = list(cohort.items())[index::stride]
    def job(pair):
        repo,sha = pair
        for attempt in range(2):
            try:
                cells = worker(tools,repo,sha,versions,tags,store)
                if not attempt and any(c is None or c['trial']['version']=='unknown' for c in cells):
                    continue
                print(repo,[c and (c['original']['category'],c['trial']['category']) for c in cells],flush=True)
                return repo,cells
            except (ValueError,OSError,subprocess.SubprocessError,KeyError,TypeError) as e:
                print(repo,type(e).__name__,flush=True)
        return repo,[None]*len(versions)
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        results = dict(pool.map(job,repos))
    Path(f'part-{index}.json').write_text(json.dumps(results))

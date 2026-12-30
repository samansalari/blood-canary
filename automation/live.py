"""Bounded rolling sample, independent of the pinned release benchmark."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import scan
import report

ROOT = Path('site/live')
LIMIT = 16
QUERY = """query($cursor:String) {
  search(query:"topic:blood-lang fork:false archived:false sort:updated-desc",
         type:REPOSITORY,first:25,after:$cursor) {
    pageInfo { hasNextPage endCursor }
    nodes { ... on Repository {
      nameWithOwner isArchived isFork isPrivate diskUsage
      defaultBranchRef { target { ... on Commit {
        oid tree { entries { name type } }
      } } }
    } }
  }
}"""


def page(cursor):
    args = ['gh','api','graphql','-f','query='+QUERY]
    if cursor:
        args.extend(['-f','cursor='+cursor])
    response = json.loads(subprocess.check_output(args, timeout=60))
    if response.get('errors'):
        raise ValueError('incomplete discovery')
    return response['data']['search']


def has_source(name, sha):
    # Resolve the tree from the same commit, even if HEAD moves after discovery.
    tree = json.loads(subprocess.check_output([
        'gh','api',f'repos/{name}/git/trees/{sha}?recursive=1'],timeout=45))
    return eligible_tree(tree)


def eligible_tree(tree):
    entries = tree['tree']
    return (not tree['truncated'] and len(entries) < 30000
            and sum(e.get('size',0) for e in entries) <= 38_000_000
            and all(e['mode'] not in ('120000','160000') for e in entries)
            and any(e['type']=='blob' and e['path'].endswith('.blood')
                    and e['path'].split('/')[-1] not in ('package.blood','workspace.blood')
                    for e in entries))


def discover(fetch=page, inspect=has_source):
    selected = {}
    cursor = None
    for _ in range(2):
        result = fetch(cursor)
        for repo in result['nodes']:
            if not repo or repo['isFork'] or repo['isArchived'] or repo['isPrivate']:
                continue
            name = repo['nameWithOwner']
            if name.lower() in selected or (repo.get('diskUsage') or 0)>40000:
                continue
            if not re.fullmatch('[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+',name) or name.split('/')[1] in ('.','..'):
                continue
            head = (repo['defaultBranchRef'] or {}).get('target')
            if not head or not re.fullmatch('[0-9a-f]{40}',head['oid']):
                continue
            files = {f['name'] for f in head['tree']['entries'] if f['type']=='blob'}
            if files.intersection({'package.blood','workspace.blood'}) and inspect(name,head['oid']):
                selected.setdefault(name.lower(),(name,head['oid']))
            if len(selected)==LIMIT:
                break
        if len(selected)==LIMIT or not result['pageInfo']['hasNextPage']:
            break
        cursor = result['pageInfo']['endCursor']
    if len(selected)<LIMIT:
        raise ValueError('partial sample, retaining previous index')
    return dict(sorted(selected.values()))


def prepare():
    benchmark = json.loads(Path('site/latest.json').read_text())
    if os.getenv('GITHUB_EVENT_NAME')=='workflow_run' and (ROOT/'latest.json').exists():
        if json.loads((ROOT/'latest.json').read_text())['benchmark_run']==benchmark['run']:
            return
    if os.getenv('REPLAY_LIVE')=='true':
        prior = json.loads((ROOT/'latest.json').read_text())
        cohort = prior['commits']
        if len(cohort)!=LIMIT or any(not re.fullmatch(r'[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+',name)
                or name.split('/')[1] in ('.','..') or not re.fullmatch('[a-f0-9]{40}',sha)
                for name,sha in cohort.items()):
            raise ValueError('invalid live replay inputs')
        print('replay_of='+prior['run'])
    else:
        cohort = discover()
    releases = json.loads(subprocess.check_output(
        ['gh','api','--paginate','--slurp','repos/anomalyco/blood/releases?per_page=100'],timeout=90))
    target = benchmark['versions'][-1]
    eligible = [r for group in releases for r in group
                if re.fullmatch(r'v\d+\.\d+\.\d+',r['tag_name']) and
                tuple(map(int,r['tag_name'][1:].split('.'))) <= tuple(map(int,target.split('.')))]
    versions = scan.plan(eligible, {r['tag_name'][1:] for r in eligible}, True)
    if list(versions)!=benchmark['versions']:
        raise ValueError('compiler set differs from benchmark')
    print('versions='+json.dumps(versions,separators=(',',':')))
    print('cohort='+json.dumps(cohort,separators=(',',':')))


def link_benchmark(site):
    # The benchmark can predate the first live deployment.
    for filename in ('index.html', 'trial.html'):
        path = site / filename
        html = path.read_text()
        marker = '<a href="latest.json">Statistics</a>'
        if 'href="live/"' not in html:
            if marker not in html:
                raise ValueError('missing benchmark navigation')
            path.write_text(html.replace(marker, marker+' · <a href="live/">Live index</a>',1))


def render():
    cohort = json.loads(os.environ['COHORT'])
    versions = list(json.loads(os.environ['VERSIONS']))
    benchmark = json.loads(Path('site/latest.json').read_text())
    if len(cohort)!=LIMIT or versions != benchmark['versions']:
        raise ValueError('invalid live metadata')
    rows = {}
    for i in range(4):
        shard = json.loads(Path(f'part-{i}.json').read_text())
        if set(shard)!=set(list(cohort)[i::4]):
            raise ValueError('wrong live shard')
        rows.update(shard)
    run = os.environ['GITHUB_RUN_ID']+'-'+os.environ['GITHUB_RUN_ATTEMPT']
    if not re.fullmatch(r'\d+-\d+',run):
        raise ValueError('bad run')
    folder = ROOT/'history'/run
    folder.mkdir(parents=True)
    meta = dict(schema=1,cohort='live',mode='original',platform='linux-x86_64',
                source='topic:blood-lang, recent updates with root manifest and bounded source tree',run=run,
                benchmark_run=benchmark['run'],versions=versions,repositories=len(cohort),
                checks=len(cohort)*len(versions),commits=cohort,date=datetime.now(timezone.utc).isoformat())
    if os.getenv('REPLAY_OF'):
        meta['replay_of'] = os.environ['REPLAY_OF']
    pages = {}
    for mode,filename,title in [('original','index.html','Original locks'),('trial','trial.html','Upgrade trial')]:
        reports = [report.report(n,versions,rows[n],mode) for n in cohort]
        for record in reports:
            record['commit'] = cohort[record['project']]
        for i in range(len(versions)):
            cells = [r['rows'][i] for r in reports]
            if sum(c['category']=='worker-error' for c in cells)>2 or not any(c['verdict']!='error' for c in cells):
                raise ValueError('unhealthy live index')
        data = folder/(mode+'.jsonl')
        data.write_text(''.join(json.dumps(r,separators=(',',':'))+'\n' for r in reports))
        summary = dict(metrics=report.stats(reports),data=str(data.relative_to(ROOT)))
        if mode=='original':
            meta.update(summary)
        else:
            meta['trial']=summary
        html = subprocess.check_output(['./canary','dashboard',data],text=True)
        note = 'A trial may refresh dependencies or stage reviewed inputs.' if mode=='trial' else 'Original locks only.'
        intro = f"""<h1>Live ecosystem index</h1>
        <p>{LIMIT} recently updated Blood projects · {title} · {meta['date']} · Linux x86-64</p>
        <p>{note} Follow a project name to its checked commit. Compare versions within a run.</p>
        <p><a href="../">Pinned benchmark</a> · <a href="index.html">Original locks</a> ·
        <a href="trial.html">Upgrade trial</a> · <a href="latest.json">Metadata</a> · <a href="{summary['data']}">JSONL</a></p>"""
        marker = '<h1>Compatibility matrix</h1>'
        if marker not in html:
            raise ValueError('unexpected dashboard template')
        pages[filename]=html.replace(marker,intro)
    link_benchmark(ROOT.parent)
    for filename,html in pages.items():
        (ROOT/filename).write_text(html)
    for path in (ROOT/'latest.json',folder/'summary.json'):
        path.write_text(json.dumps(meta,indent=2)+'\n')


if __name__=='__main__':
    if sys.argv[1]=='prepare':
        prepare()
    elif sys.argv[1]=='render':
        render()
    else:
        scan.shard(int(sys.argv[1]),json.loads(os.environ['VERSIONS']),json.loads(os.environ['COHORT']),4)

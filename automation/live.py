"""Live ecosystem index: every public Blood project that discovery can validate.

It is independent of the pinned benchmark. Discovery reads GitHub topics and the Awesome Blood
catalog, keeps what has a root manifest and Blood source in a bounded tree, and pins each
project to the commit it saw. A run checks only projects whose commit or compiler set changed.
"""
from collections import Counter
import concurrent.futures
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import scan
import report

ROOT = Path('site/live')
PLAN = Path('live-plan.json')
MODES = ('original', 'trial')
SHARDS = 16         # runners per run, two projects at a time on each
BATCH = 1600        # projects checked per run, 100 on each runner at a measured 15 s or less each. The rest wait
INSPECTIONS = 700   # recursive tree lookups per run, inside the workflow token's hourly quota
TOPICS = ('blood-lang', 'bloodlang', 'blood-language')
CATALOG = 'neiii/awesome-blood'
EPOCH = date(2008, 1, 1)
FIELDS = """databaseId nameWithOwner isArchived isFork isPrivate diskUsage
  defaultBranchRef { target { ... on Commit { oid tree { entries { name type } } } } }"""
SEARCH = """query($q:String!,$cursor:String) {
  search(query:$q,type:REPOSITORY,first:50,after:$cursor) {
    repositoryCount pageInfo { hasNextPage endCursor } nodes { ... on Repository { %s } }
  }
}""" % FIELDS
REASON = 'root manifest and Blood source in a bounded tree'


def graphql(query, tolerate=(), **variables):
    """One GraphQL answer. An error outside `tolerate` means the answer is incomplete."""
    args = ['gh', 'api', 'graphql', '-f', 'query=' + query]
    for key, value in variables.items():
        if value is not None:
            args += ['-f', f'{key}={value}']
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            response = json.loads(subprocess.run(args, capture_output=True, text=True, timeout=90).stdout)
        except (ValueError, subprocess.SubprocessError):
            continue
        if response.get('data') and all(e.get('type') in tolerate for e in response.get('errors', [])):
            return response['data']
    raise ValueError('incomplete discovery')


def search_page(query, cursor):
    return graphql(SEARCH, q=query, cursor=cursor)['search']


def lookup_page(names):
    """Metadata for named repositories. A renamed one answers under its current name, a missing one is absent."""
    body = ' '.join('r%d: repository(owner:%s,name:%s) { %s }' % (i, *map(json.dumps, name.split('/')), FIELDS)
                    for i, name in enumerate(names))
    return [repo for repo in graphql('query { ' + body + ' }', tolerate=('NOT_FOUND',)).values() if repo]


def read_catalog():
    return subprocess.check_output(['gh', 'api', '-H', 'Accept: application/vnd.github.raw',
                                    f'repos/{CATALOG}/contents/projects.json'], timeout=60)


def inspect(name, sha):
    # Resolve the tree from the same commit, even if HEAD moves after discovery.
    try:
        tree = json.loads(subprocess.check_output(
            ['gh', 'api', f'repos/{name}/git/trees/{sha}?recursive=1'], timeout=45, stderr=subprocess.DEVNULL))
    except (ValueError, subprocess.SubprocessError):
        return 'unavailable'
    return tree_status(tree)


def tree_status(tree):
    """'ok', or why a source tree cannot be checked safely and completely."""
    entries = tree['tree']
    if tree['truncated'] or len(entries) >= 30000 or sum(e.get('size', 0) for e in entries) > 38_000_000:
        return 'unbounded-tree'
    if any(e['mode'] in ('120000', '160000') for e in entries):
        return 'links-or-submodules'
    if not any(e['type'] == 'blob' and e['path'].endswith('.blood')
               and e['path'].split('/')[-1] not in ('package.blood', 'workspace.blood') for e in entries):
        return 'no-blood-source'
    return 'ok'


def search(topic, page, start, end):
    """Every repository with a topic created in a date range. GitHub returns at most 1,000 results
    for one query, so a fuller range is split until each part fits."""
    query = f'topic:{topic} fork:false archived:false created:{start}..{end}'
    result = page(query, None)
    total = result['repositoryCount']
    if total > 1000:
        if start == end:
            raise ValueError('incomplete discovery')
        middle = start + (end - start) // 2
        yield from search(topic, page, start, middle)
        yield from search(topic, page, middle + timedelta(1), end)
        return
    seen = 0
    while True:
        seen += len(result['nodes'])
        yield from filter(None, result['nodes'])
        if not result['pageInfo']['hasNextPage']:
            break
        result = page(query, result['pageInfo']['endCursor'])
    if seen < total * 0.9:
        raise ValueError('incomplete discovery')


def catalog(text):
    """GitHub repositories the catalog names, whatever page of them it links to."""
    names = {}      # GitHub names are case-insensitive, so the first spelling stands for all of them
    for project in json.loads(text)['projects']:
        match = re.match(r'https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/|$)', str(project.get('url')))
        if match and match[2] not in ('.', '..'):
            names.setdefault((match[1] + '/' + match[2]).lower(), match[1] + '/' + match[2])
    if len(names) < 20:
        raise ValueError('incomplete discovery')
    return [names[key] for key in sorted(names)]


def excluded():
    lines = Path('automation/live-exclude.tsv').read_text().splitlines()
    return {line.split('\t')[0].lower() for line in lines if line and not line.startswith('#')}


def classify(repo, banned):
    """Why a repository stays out of the index, or None. Reads GitHub metadata only."""
    name = repo['nameWithOwner']
    if not re.fullmatch('[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+', name) or name.split('/')[1] in ('.', '..'):
        return 'invalid-name'
    for flag, reason in (('isPrivate', 'private'), ('isFork', 'fork'), ('isArchived', 'archived')):
        if repo[flag]:
            return reason
    if name.lower() in banned:
        return 'excluded'
    head = (repo['defaultBranchRef'] or {}).get('target') or {}
    if not re.fullmatch('[0-9a-f]{40}', head.get('oid', '')):
        return 'empty'
    if (repo.get('diskUsage') or 0) > 40000:
        return 'oversized'
    if not {'package.blood', 'workspace.blood'} & {f['name'] for f in head['tree']['entries'] if f['type'] == 'blob'}:
        return 'no-root-manifest'
    return None


def discover(previous, today, page=search_page, lookup=lookup_page, read=read_catalog, look=inspect):
    """The index for today: accepted projects pinned to a commit, and a count for every reason to skip.

    `previous` is the last published index. A tree already judged at the same commit is not fetched again.
    """
    found = {}      # GitHub's numeric ID is the identity, so a renamed or re-cased repository appears once
    def note(repo, source):
        found.setdefault(repo['databaseId'], (repo, set()))[1].add(source)
    for topic in TOPICS:
        for repo in search(topic, page, EPOCH, today):
            note(repo, 'topic:' + topic)
    listed = catalog(read())
    for i in range(0, len(listed), 40):
        for repo in lookup(listed[i:i + 40]):
            note(repo, 'catalog:' + CATALOG)
    counts = Counter(source for _, sources in found.values() for source in sources)

    banned, known, judged = excluded(), previous.get('projects', {}), previous.get('rejected', {})
    projects, rejected, skipped, queue = {}, {}, Counter(), []
    for repo, sources in sorted(found.values(), key=lambda pair: pair[0]['nameWithOwner'].lower()):
        reason = classify(repo, banned)
        if reason:
            skipped[reason] += 1
            continue
        name, sha = repo['nameWithOwner'], repo['defaultBranchRef']['target']['oid']
        entry = dict(id=repo['databaseId'], sha=sha, sources=sorted(sources), reason=REASON,
                     first_seen=known.get(name, {}).get('first_seen', today.isoformat()))
        if known.get(name, {}).get('sha') == sha:
            projects[name] = entry
        elif judged.get(name, [None])[0] == sha:
            rejected[name] = judged[name]
            skipped[judged[name][1]] += 1
        else:
            queue.append((name, entry))
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        verdicts = list(pool.map(lambda item: look(item[0], item[1]['sha']), queue[:INSPECTIONS]))
    if verdicts.count('unavailable') > max(3, len(verdicts) // 20):
        raise ValueError('incomplete discovery')
    for (name, entry), verdict in zip(queue, verdicts + ['inspection-queued'] * len(queue[INSPECTIONS:])):
        if verdict == 'ok':
            projects[name] = entry
        elif verdict in ('unavailable', 'inspection-queued') and name in known:
            projects[name] = known[name]      # the last accepted commit stays until the new one is judged
        else:
            skipped[verdict] += 1
            if verdict not in ('unavailable', 'inspection-queued'):
                rejected[name] = [entry['sha'], verdict]
    # An empty or sharply smaller answer is an API problem until a person says otherwise.
    if not counts['topic:' + TOPICS[0]] or len(projects) < len(known) * 0.6:
        raise ValueError('partial discovery, retaining previous index')
    return dict(schema=1, date=today.isoformat(), sources=dict(sorted(counts.items())), candidates=len(found),
                projects=dict(sorted(projects.items(), key=lambda item: item[0].lower())),
                rejected=rejected, skipped=dict(sorted(skipped.items())))


def load(path):
    return json.loads(path.read_text()) if path.is_file() else None


def published(latest, mode):
    """Rows of the last publication by project."""
    path = (latest or {}).get('data') if mode == 'original' else ((latest or {}).get('trial') or {}).get('data')
    if not path or not re.fullmatch(r'[\w./-]+', path) or '..' in path:
        return {}
    return {r['project']: r for r in map(json.loads, (ROOT / path).read_text().splitlines())}


def pending(projects, rows):
    """Projects whose published rows do not describe the discovered commit. Never-checked ones go first."""
    stale = lambda name: (rows[name].get('commit') != projects[name]['sha']
                          or any(r['category'] == 'worker-error' for r in rows[name]['rows']))
    todo = [n for n in projects if n not in rows] + [n for n in projects if n in rows and stale(n)]
    return {n: projects[n]['sha'] for n in todo[:BATCH]}


def toolchains(benchmark):
    releases = json.loads(subprocess.check_output(
        ['gh', 'api', '--paginate', '--slurp', 'repos/anomalyco/blood/releases?per_page=100'], timeout=90))
    target = benchmark['versions'][-1]
    eligible = [r for group in releases for r in group
                if re.fullmatch(r'v\d+\.\d+\.\d+', r['tag_name']) and
                tuple(map(int, r['tag_name'][1:].split('.'))) <= tuple(map(int, target.split('.')))]
    versions = scan.plan(eligible, {r['tag_name'][1:] for r in eligible}, True)
    if list(versions) != benchmark['versions']:
        raise ValueError('compiler set differs from benchmark')
    return versions


def prepare():
    benchmark = json.loads(Path('site/latest.json').read_text())
    latest = load(ROOT / 'latest.json')
    # A release scan that changed nothing needs no new index, unless projects are still queued.
    queued = not latest or 'coverage' not in latest or latest['coverage']['waiting'] \
        or latest['discovery']['skipped'].get('inspection-queued')
    if os.getenv('GITHUB_EVENT_NAME') == 'workflow_run' and not queued and latest['benchmark_run'] == benchmark['run']:
        return
    versions = toolchains(benchmark)
    previous = load(ROOT / 'index.json') or {}
    trial = published(latest, 'trial')
    rows = {name: row for name, row in published(latest, 'original').items() if name in trial}
    plan = dict(versions=versions)
    if os.getenv('REPLAY_LIVE') == 'true':
        # A controlled rerun: the published commits again, inconclusive rows first, no new discovery.
        if not previous.get('projects'):
            raise ValueError('invalid live replay inputs')
        conclusive = lambda name: all(r['verdict'] != 'error' for r in rows.get(name, {'rows': [{'verdict': 'error'}]})['rows'])
        index = previous
        todo = {name: index['projects'][name]['sha'] for name in sorted(index['projects'], key=conclusive)[:BATCH]}
        plan['replay_of'] = latest['run']
    else:
        index = discover(previous, datetime.now(timezone.utc).date())
        # Rows made by another compiler set describe nothing here, so everything is checked again.
        same = latest and latest['versions'] == list(versions)
        todo = pending(index['projects'], rows if same else {})
    PLAN.write_text(json.dumps(dict(plan, index=index, pending=todo)))
    work = bool(todo) or set(index['projects']) != set(previous.get('projects', {}))
    print('versions=' + json.dumps(versions, separators=(',', ':')))
    print(f'pending={len(todo)}')
    print('work=' + str(work).lower())


def link_benchmark(site):
    # The benchmark can predate the first live deployment.
    for filename in ('index.html', 'trial.html'):
        path = site / filename
        html = path.read_text()
        marker = '<a href="latest.json">Statistics</a>'
        if 'href="live/"' not in html:
            if marker not in html:
                raise ValueError('missing benchmark navigation')
            path.write_text(html.replace(marker, marker + ' · <a href="live/">Live index</a>', 1))


def changes(before, after, run, day):
    """Verdict changes between two publications of one mode, with the only cause the data can support."""
    for record in after:
        old = before.get(record['project'])
        if not old:
            continue
        earlier = {r['version']: r for r in old['rows']}
        for row in record['rows']:
            was = earlier.get(row['version'])
            if was and was['verdict'] != row['verdict']:
                moved = old.get('commit') != record['commit']
                # The same compiler version judged both, so a compiler change is never the cause here.
                yield dict(run=run, date=day, project=record['project'], version=row['version'],
                           before=[was['verdict'], was['category']], after=[row['verdict'], row['category']],
                           commits=[old.get('commit'), record['commit']],
                           cause='project-revision' if moved else 'recheck-of-same-revision')


def assemble(plan, parts, old):
    """Rows to publish: fresh ones for the projects checked now, the last rows for the rest."""
    index, todo, versions = plan['index'], plan['pending'], list(plan['versions'])
    cells = {}
    for i, part in enumerate(parts):
        if set(part) != set(list(todo)[i::SHARDS]):
            raise ValueError('wrong live shard')
        cells.update(part)
    if set(cells) != set(todo):
        raise ValueError('wrong live shard')
    records, waiting, reused = {mode: [] for mode in MODES}, Counter(), 0
    for name, entry in index['projects'].items():
        if name in cells:
            for mode in MODES:
                records[mode].append(dict(report.report(name, versions, cells[name], mode), commit=todo[name]))
        elif name in old['original'] and name in old['trial']:
            reused += 1
            waiting['newer-revision-queued'] += old['original'][name].get('commit') != entry['sha']
            for mode in MODES:
                records[mode].append(old[mode][name])
        else:
            waiting['first-check-queued'] += 1
    fresh = [r for r in records['original'] if r['project'] in cells]
    for i in range(len(versions)):
        if sum(r['rows'][i]['category'] == 'worker-error' for r in fresh) > max(2, len(fresh) // 20):
            raise ValueError('unhealthy live index')
    if not any(row['verdict'] != 'error' for r in records['original'] for row in r['rows']):
        raise ValueError('unhealthy live index')
    coverage = dict(indexed=len(index['projects']), published=len(records['original']), checked=len(cells),
                    reused=reused, waiting={k: v for k, v in sorted(waiting.items()) if v})
    return records, coverage


def columns(records, versions):
    return [dict(Counter(r['rows'][i]['verdict'] for r in records), version=v) for i, v in enumerate(versions)]


def render():
    plan = json.loads(PLAN.read_text())
    versions = list(plan['versions'])
    benchmark = json.loads(Path('site/latest.json').read_text())
    if versions != benchmark['versions']:
        raise ValueError('invalid live metadata')
    run = os.environ['GITHUB_RUN_ID'] + '-' + os.environ['GITHUB_RUN_ATTEMPT']
    if not re.fullmatch(r'\d+-\d+', run):
        raise ValueError('bad run')
    latest = load(ROOT / 'latest.json')
    old = {mode: published(latest, mode) for mode in MODES}
    same = latest and latest['versions'] == versions
    parts = [json.loads(Path(f'part-{i}.json').read_text()) for i in range(SHARDS)] if plan['pending'] else []
    records, coverage = assemble(plan, parts, old if same else {mode: {} for mode in MODES})
    index, now = plan['index'], datetime.now(timezone.utc)
    ROOT.mkdir(parents=True, exist_ok=True)
    for mode in MODES:
        (ROOT / f'{mode}.jsonl').write_text(''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in records[mode]))
        moved = list(changes(old[mode], records[mode], run, now.date().isoformat()))
        with (ROOT / 'changes.jsonl').open('a') as log:
            log.writelines(json.dumps(dict(c, mode=mode), separators=(',', ':')) + '\n' for c in moved)
    (ROOT / 'index.json').write_text(json.dumps(index, indent=1) + '\n')
    # The first keys are the contract of the earlier rolling sample: paths resolve relative to live/.
    meta = dict(schema=1, cohort='live', mode='original', platform='linux-x86_64',
                source='GitHub topics ' + ', '.join(TOPICS) + f' and the {CATALOG} catalog: ' + REASON,
                run=run, benchmark_run=benchmark['run'], versions=versions, repositories=coverage['published'],
                checks=coverage['published'] * len(versions),
                commits={r['project']: r['commit'] for r in records['original']},
                date=now.isoformat(timespec='seconds'), metrics=report.stats(records['original']), data='original.jsonl',
                trial=dict(metrics=report.stats(records['trial']), data='trial.jsonl'),
                index='index.json', changes='changes.jsonl', history='history.jsonl',
                discovery=dict(sources=index['sources'], candidates=index['candidates'], skipped=index['skipped']),
                coverage=coverage)
    if plan.get('replay_of'):
        meta['replay_of'] = plan['replay_of']
    (ROOT / 'latest.json').write_text(json.dumps(meta, indent=2) + '\n')
    with (ROOT / 'history.jsonl').open('a') as log:
        log.write(json.dumps(dict(run=run, date=meta['date'], versions=versions, coverage=coverage,
                                  columns={mode: columns(records[mode], versions) for mode in MODES}),
                             separators=(',', ':')) + '\n')
    gaps = ' · '.join(f'{count} {reason}' for reason, count in
                      {**index['skipped'], **coverage['waiting']}.items()) or 'none'
    for mode, filename, title, note in (
            ('original', 'index.html', 'Original locks', 'Each project is checked with the lock it ships.'),
            ('trial', 'trial.html', 'Upgrade trial', 'Blocked checks are retried in a disposable copy with a '
             'refreshed lock. A pass here does not certify the shipped lock.')):
        html = subprocess.check_output(['./canary', 'dashboard', ROOT / f'{mode}.jsonl'], text=True)
        marker = '<h1>Compatibility matrix</h1>'
        if marker not in html:
            raise ValueError('unexpected dashboard template')
        intro = f"""<h1>Live ecosystem index · {title}</h1>
    <p>{coverage['published']} public Blood projects on Blood {', '.join(versions)} · Linux x86-64 · last update {meta['date']}</p>
    <p>{note} Each project name links to the commit that was checked. Revisions move between runs, so compare
    compilers within a row and use the <a href="../">pinned benchmark</a> for trends across releases.</p>
    <p>Checked in this run: {coverage['checked']} · carried over unchanged: {coverage['reused']} ·
    discovered candidates: {index['candidates']} · not shown: {gaps}</p>
    <p><a href="index.html">Original locks</a> · <a href="trial.html">Upgrade trial</a> · <a href="latest.json">Metadata</a> ·
    <a href="{mode}.jsonl">JSONL</a> · <a href="index.json">Discovery index</a> · <a href="changes.jsonl">Verdict changes</a> ·
    <a href="history.jsonl">Run history</a> · <a href="https://github.com/samansalari/blood-canary/actions/runs/{run.split('-')[0]}">Run</a></p>"""
        (ROOT / filename).write_text(html.replace(marker, intro))
    link_benchmark(ROOT.parent)


if __name__ == '__main__':
    if sys.argv[1] == 'prepare':
        prepare()
    elif sys.argv[1] == 'render':
        render()
    else:
        plan = json.loads(PLAN.read_text())
        scan.shard(int(sys.argv[1]), plan['versions'], plan['pending'], SHARDS)

"""Validate all shards and render separate, public-safe reports with Canary."""
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import subprocess
from scan import sources, SHARDS

MODES = ('cold', 'original', 'trial')
STATES = {'unchanged':'', 'refreshed':'Lock regenerated for this compiler. ',
          'restored':'Reviewed workspace members restored. ',
          'restored-refreshed':'Reviewed workspace members restored and lock regenerated. ',
          'resolution-failed':'Dependency resolution failed. Original result retained.'}
PHASES = {'copy','identify','cold','fetch','original','restore','restored','update','lock','trial','cleanup'}
SITE = Path('site')


def clean(raw, version):
    if raw is None or raw.get("version") == "unknown":
        return dict(compiler='blood-'+version, version=version, verdict='error',
                    category='worker-error', evidence='No usable compiler response', elapsed_ms=0)
    if raw['version'] != version or raw['verdict'] not in ('pass','error','fail'):
        raise ValueError('unexpected compiler identity or verdict')
    category = raw['category']
    if not re.fullmatch('[a-z-]{1,40}', category):
        raise ValueError('invalid category')
    # Never publish third-party strings, runner paths, code excerpts or raw diagnostics.
    match = re.search(r'rejected ([a-z_]{1,64}):',raw['evidence'])
    return dict(compiler='blood-'+version, version=version, verdict=raw['verdict'],
                category=category, evidence=match[1] if match else '',
                elapsed_ms=max(0,int(raw['elapsed_ms'])))


def transition(a,b):
    if 'error' in (a,b):
        return 'inconclusive'
    return {('pass','pass'):'stable', ('fail','pass'):'recovered',
            ('pass','fail'):'regression', ('fail','fail'):'still-failing'}[a,b]


def report(name, versions, cells, mode):
    if len(cells)!=len(versions):
        raise ValueError('bad shard width')
    rows=[]
    for version, cell in zip(versions,cells):
        row = clean(cell and cell[mode],version)
        if cell:
            if cell['state'] not in STATES:
                raise ValueError('bad state')
            if mode=='trial':
                note=STATES[cell['state']]
                row['evidence']=note if cell['state']=='resolution-failed' else note+row['evidence']
        rows.append(row)
    results=[r['verdict'] for r in rows]
    return dict(schema=1, project=name, rows=rows,
                transitions=[transition(a,b) for a,b in zip(results,results[1:])],
                exit_code=2 if 'error' in results else int('fail' in results))


def diagnose(cell):
    """What a worker did for one compiler, reduced to fixed vocabulary and numbers."""
    if cell is None:
        return None
    for x in (cell['before'],cell['after']):
        if x is not None and not re.fullmatch('[a-f0-9]{64}',x):
            raise ValueError('bad lock hash')
    steps=[]
    for step in cell['phases']:
        if step['phase'] not in PHASES or step['exit'] not in (None,*range(-255,256)):
            raise ValueError('bad phase')
        category=step.get('category')
        if category is not None and not re.fullmatch('[a-z-]{1,40}',category):
            raise ValueError('invalid category')
        steps.append(dict(phase=step['phase'],exit=step['exit'],seconds=round(float(step['seconds']),1),category=category))
    if cell['failure'] not in (None,'budget','lock',*PHASES) or not all(re.fullmatch(r'[\w-]+(/[\w.-]+)*',m) for m in cell['restored']):
        raise ValueError('bad diagnostics')
    return dict(state=cell['state'],halted=cell['failure'],before=cell['before'],after=cell['after'],
                lock_changes=len(cell['changes']),restored=cell['restored'],phases=steps)


def stats(reports):
    rows=[row for r in reports for row in r['rows']]
    return dict(verdicts=Counter(row['verdict'] for row in rows),
                unknowns=Counter(row['category'] for row in rows if row['verdict']=='error'),
                incomplete=sum(r['exit_code']==2 for r in reports),
                regressions=sum('regression' in r['transitions'] for r in reports))


def compare(before, after):
    """Outcome of every cell between two runs of one cohort and mode, counted without merging classes.

    Rows are matched by project and compiler. A cell that is still unknown stays residual
    however specific its new label is.
    """
    later = {r['project']:r['rows'] for r in after}
    cells, counts = [], Counter()
    for record in before:
        for old, new in zip(record['rows'], later[record['project']], strict=True):
            if old['version'] != new['version']:
                raise ValueError('compiler order changed')
            was, now = old['verdict']=='error', new['verdict']=='error'
            outcome = ('residual-unknown' if now else 'resolved-'+('pass' if new['verdict']=='pass' else 'rejection')) if was \
                else 'new-unknown' if now else 'changed-verdict' if old['verdict']!=new['verdict'] else 'same'
            counts[outcome] += 1
            if outcome != 'same':
                cells.append(dict(project=record['project'],version=old['version'],outcome=outcome,
                                  before=[old['verdict'],old['category']],after=[new['verdict'],new['category']]))
    return dict(counts=counts, cells=cells)


def archive(version):
    """Keep the snapshot a rerun is about to replace, under the run that produced it."""
    summary = SITE/f'history/{version}.json'
    if not summary.is_file():
        return None
    run = json.loads(summary.read_text())['run']
    kept = SITE/'history/runs'/run
    if not (run.isdigit() and not kept.exists()):
        return run if kept.exists() else None
    kept.mkdir(parents=True)
    for path in sorted((SITE/'history').glob(version+'*.json*')):
        (kept/path.name).write_bytes(path.read_bytes())
    return run


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def consolidate(versions):
    merged={}
    cohort=sources()
    for i in range(SHARDS):
        partial=json.loads(Path(f'part-{i}.json').read_text())
        if set(partial)!=set(list(cohort)[i::SHARDS]):
            raise ValueError('wrong cohort')
        merged.update(partial)
    records={m:[report(name,versions,merged[name],m) for name in cohort] for m in MODES}
    for i in range(len(versions)):
        rows=[r['rows'][i] for r in records['original']]
        if sum(row['verdict']!='error' for row in rows)<10 or sum(row['category']=='worker-error' for row in rows)>5:
            raise ValueError('unhealthy scan, keeping previous dashboard')
    return records,merged


def main():
    versions=list(json.loads(os.environ['VERSIONS']))
    if len(versions)!=3 or not all(re.fullmatch(r'\d+\.\d+\.\d+',v) for v in versions):
        raise ValueError('bad version metadata')
    v=versions[-1]
    records,merged=consolidate(versions)
    metrics={m:stats(records[m]) for m in MODES}
    print(json.dumps(metrics,indent=2))
    meta=dict(schema=1,platform='linux-x86_64',versions=versions,date=datetime.now(timezone.utc).date().isoformat(),
              data=f'history/{v}.jsonl',sources='sources.tsv',repositories=len(merged),checks=len(merged)*3,
              run=os.environ['GITHUB_RUN_ID'],metrics=metrics)
    if not meta['run'].isdigit():
        raise ValueError('bad run')
    previous=archive(v)
    files={}
    for mode in MODES:
        path=SITE/'history'/(v+('' if mode=='original' else '-'+mode)+'.jsonl')
        path.write_text(''.join(json.dumps(r,separators=(',',':'))+'\n' for r in records[mode]))
        files[mode]=path
    # Raw compiler text stays in the run artifact. The public file has phases, exits and lock digests only.
    detail={name:[diagnose(cell) for cell in cells] for name,cells in merged.items()}
    locks={name:[d and {k:d[k] for k in ('state','before','after')} for d in cells] for name,cells in detail.items()}
    meta['locks']=f'history/{v}-locks.json'
    (SITE/meta['locks']).write_text(json.dumps(locks)+'\n')
    meta['diagnostics']=f'history/{v}-diagnostics.json'
    (SITE/meta['diagnostics']).write_text(json.dumps(detail,separators=(',',':'))+'\n')
    meta['halted']=Counter(d['halted'] for cells in detail.values() for d in cells if d and d['halted'])
    if previous:
        # Same cohort, commits, platform and compilers as the replaced run, so cells compare one to one.
        earlier=json.loads((SITE/'history/runs'/previous/f'{v}.json').read_text())
        if earlier['versions']==versions and earlier['platform']==meta['platform']:
            changes={m:compare(load(SITE/'history/runs'/previous/files[m].name),records[m]) for m in MODES}
            meta['recovery']=f'history/{v}-recovery.json'
            (SITE/meta['recovery']).write_text(json.dumps(dict(before=previous,after=meta['run'],modes=changes),indent=1)+'\n')
            print(json.dumps({m:changes[m]['counts'] for m in MODES},indent=2))
    for p in [SITE/'latest.json', SITE/f'history/{v}.json']:
        p.write_text(json.dumps(meta,indent=2)+'\n')
    counts=[metrics[m]['verdicts'].get('error',0) for m in MODES]
    header=f"""<section style="padding:16px;background:#fff;border-left:4px solid #e5b500">
    <strong>Blood {v} · Linux x86-64 · {meta['date']}</strong>
    <p>100 pinned projects · 300 cells · Unknowns before recovery: {counts[0]} · Original locks: {counts[1]} · Upgrade trial: {counts[2]}</p>
    <a href="index.html">Original locks</a> · <a href="trial.html">Upgrade trial</a> · <a href="latest.json">Statistics</a> · <a href="{meta['diagnostics']}">Diagnostics</a> · <a href="sources.tsv">Commits</a> · <a href="https://github.com/samansalari/blood-canary/actions/runs/{meta['run']}">Run</a>
    </section>"""
    for mode,filename,title in [('original','index.html','Original locks'),('trial','trial.html','Upgrade trial')]:
        html=subprocess.check_output(['./canary','dashboard',files[mode]],text=True)
        intro='Only cached or fetched dependencies matching the original lock.' if mode=='original' else 'For blocked checks only, retry with refreshed dependencies in a separate copy. An upgrade pass does not certify the original lock.'
        html=html.replace('<h1>Compatibility matrix</h1>',f'<h1>{title}</h1>{header}<p>{intro} <a href="{files[mode].relative_to(SITE)}">Download JSONL</a></p>')
        (SITE/filename).write_text(html)


if __name__=='__main__':
    main()

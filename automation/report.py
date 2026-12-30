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
STATES = {'unchanged','refreshed','resolution-failed','restored','restored-refreshed','restored-blocked'}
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
            if mode=='trial' and cell['state'] in ('refreshed','restored-refreshed'):
                row['evidence']='Lock regenerated for this compiler. '+row['evidence']
            if mode=='trial' and cell['state'].startswith('restored'):
                row['evidence']='Pinned workspace inputs staged. '+row['evidence']
            if mode=='trial' and cell['state'] in ('resolution-failed','restored-blocked'):
                reason = cell.get('resolution')
                if reason in ('official-package-missing','mirror-missing') and row['verdict']=='error':
                    row['category']=reason
                    row['evidence']='Upgrade blocked. See the original view for the shipped lock result.'
                else:
                    row['evidence']+=' Dependency resolution failed. Previous result retained.'
        rows.append(row)
    results=[r['verdict'] for r in rows]
    return dict(schema=1, project=name, rows=rows,
                transitions=[transition(a,b) for a,b in zip(results,results[1:])],
                exit_code=2 if 'error' in results else int('fail' in results))


def stats(reports):
    rows=[row for r in reports for row in r['rows']]
    return dict(verdicts=Counter(row['verdict'] for row in rows),
                unknowns=Counter(row['category'] for row in rows if row['verdict']=='error'),
                incomplete=sum(r['exit_code']==2 for r in reports),
                regressions=sum('regression' in r['transitions'] for r in reports))


def consolidate(versions):
    merged={}
    cohort=sources()
    for i in range(SHARDS):
        partial=json.loads(Path(f'part-{i}.json').read_text())
        if set(partial)!=set(list(cohort)[i::SHARDS]):
            raise ValueError('wrong cohort')
        merged.update(partial)
    records={m:[report(name,versions,merged[name],m) for name in cohort] for m in MODES}
    for batch in records.values():
        for record in batch:
            record['commit'] = cohort[record['project']]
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
    files={}
    for mode in MODES:
        path=SITE/'history'/(v+('' if mode=='original' else '-'+mode)+'.jsonl')
        path.write_text(''.join(json.dumps(r,separators=(',',':'))+'\n' for r in records[mode]))
        files[mode]=path
    locks={}
    for name,cells in merged.items():
        locks[name]=[]
        for cell in cells:
            if cell and any(x is not None and not re.fullmatch('[a-f0-9]{64}',x) for x in (cell['before'],cell['after'])):
                raise ValueError('bad lock hash')
            locks[name].append({k:cell[k] for k in ('state','before','after')} if cell else None)
    meta['locks']=f'history/{v}-locks.json'
    (SITE/meta['locks']).write_text(json.dumps(locks)+'\n')
    for p in [SITE/'latest.json', SITE/f'history/{v}.json']:
        p.write_text(json.dumps(meta,indent=2)+'\n')
    counts=[metrics[m]['verdicts'].get('error',0) for m in MODES]
    header=f"""<section style="padding:16px;background:#fff;border-left:4px solid #e5b500">
    <strong>Blood {v} · Linux x86-64 · {meta['date']}</strong>
    <p>100 pinned projects · 300 cells · Unknowns before recovery: {counts[0]} · Original locks: {counts[1]} · Upgrade trial: {counts[2]}</p>
    <a href="index.html">Original locks</a> · <a href="trial.html">Upgrade trial</a> · <a href="latest.json">Statistics</a> · <a href="live/">Live index</a> · <a href="sources.tsv">Commits</a> · <a href="https://github.com/samansalari/blood-canary/actions/runs/{meta['run']}">Run</a>
    </section>"""
    for mode,filename,title in [('original','index.html','Original locks'),('trial','trial.html','Upgrade trial')]:
        html=subprocess.check_output(['./canary','dashboard',files[mode]],text=True)
        intro='Only cached or fetched dependencies matching the original lock.' if mode=='original' else 'For blocked checks only, retry with refreshed dependencies or reviewed workspace inputs in a separate copy. An upgrade pass does not certify the original lock.'
        html=html.replace('<h1>Compatibility matrix</h1>',f'<h1>{title}</h1>{header}<p>{intro} <a href="{files[mode].relative_to(SITE)}">Download JSONL</a></p>')
        (SITE/filename).write_text(html)


if __name__=='__main__':
    main()

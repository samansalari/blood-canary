"""Reproduce one pinned cell, without deployment or raw diagnostic uploads."""
import json
import os
from pathlib import Path
import report
import scan


def main():
    name = os.environ['PROJECT']
    pinned = scan.sources()
    if name in pinned:
        sha = pinned[name]
    else:
        sha = json.loads(Path('site/live/latest.json').read_text())['commits'][name]
    versions = json.loads(os.environ['VERSIONS'])
    if list(versions) != json.loads(Path('site/latest.json').read_text())['versions']:
        raise ValueError('Wait for the pending release matrix to complete')
    version = list(versions)[int(os.environ['SLOT'])]
    scan.shard(0,{version:versions[version]}, {name:sha},1)
    cells = json.loads(Path('part-0.json').read_text())[name]
    if cells == [None]:
        raise ValueError('worker returned no result')
    result = {mode:report.report(name,[version],cells,mode) for mode in report.MODES}
    result.update(commit=sha,platform='linux-x86_64',state=cells[0]['state'],
                  before=cells[0]['before'],after=cells[0]['after'])
    Path('replay.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':
    main()

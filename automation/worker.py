"""One disposable offline container per project. No repository scripts or tests."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import members

ROOT = Path('/job')


def unpack(archive, dest):
    total = 0
    with tarfile.open(archive, 'r:gz') as bundle:
        for i, member in enumerate(bundle):
            total += member.size
            if i > 30000 or total > 160_000_000:
                raise ValueError('oversized snapshot')
            if not member.isfile():
                if member.isdir():
                    continue
                raise ValueError('unsupported archive entry')
            path = dest.joinpath(*Path(member.name).parts[1:])
            if dest not in path.resolve().parents:
                raise ValueError('invalid path')
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('xb') as out:
                shutil.copyfileobj(bundle.extractfile(member), out)


def run(args, cwd, env, timeout=45):
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                          text=True, errors='replace', timeout=timeout)


def check(project, binary, env):
    p = run(['/tools/canary', 'json', str(project), binary], project, env, 450)
    return json.loads(p.stdout)['rows'][0]


def lock_id(directory):
    lock = directory / 'package.lock'
    return hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None


def seed(cache, official):
    # Blood's Git subprocess ignores caller Git config. Seed only reviewed objects.
    key = subprocess.check_output(['/tools/canary','mirror-key',official],text=True).strip()
    dest = cache / 'git'
    shutil.copytree('/mirrors', dest, ignore=shutil.ignore_patterns('official.git'))
    release = dest / (key + '.git')
    shutil.copytree(official, release)
    extra = Path('/mirrors/official.git')
    if extra.is_dir():
        # Official revisions a lock pins, added without replacing any release tag.
        subprocess.run(['git','-c','safe.directory=*','-C',str(release),'fetch','-q','--update-shallow','--no-tags',
                        str(extra),'refs/*:refs/*'],capture_output=True,timeout=120)


def staged_blocker(row, project):
    """Require a diagnostic in a file from the shipped tree before attributing a staged rejection."""
    text = row.get('evidence') or ''
    # A source diagnostic says ` at FILE:LINE:COL`. A refused manifest starts with `FILE: LINE:COL: `.
    found = re.search(r' at (\S+?\.blood):\d+:\d+', text) or re.match(r'(\S+?\.blood): \d+:\d+: ', text)
    if row['verdict'] != 'fail':
        return None
    if not found:
        return 'member-unverified'
    path = Path(found[1].removeprefix(str(project) + '/'))
    if path.is_absolute() or '..' in path.parts:
        return 'member-unverified'
    if (ROOT/'inputs'/path).is_file():
        return 'member-rejected'
    return None if (ROOT/'src'/path).is_file() else 'member-unverified'


def measure(version):
    try:
        return _measure(version)
    finally:
        for path in (ROOT/version, ROOT/('cache-'+version)):
            if path.exists():
                shutil.rmtree(path)


def _measure(version):
    project = ROOT / version
    shutil.copytree(ROOT / 'src', project)
    binary = '/tools/' + version + '/blood'
    env = dict(os.environ, CANARY_TIMEOUT='420', BLOOD_TOOLCHAIN='local', BLOOD_TOOLCHAIN_AUTO='0',
               BLOOD_PKG_CACHE=str(ROOT / ('cache-' + version)), GIT_ALLOW_PROTOCOL='file',
               BLOOD_PKG_OFFICIAL_REPO='/tools/' + version + '/upstream.git')
    original = lock_id(project)
    baseline = check(project, binary, env)
    shipped = baseline
    restore = env.get('RESTORE') if baseline['category']=='missing-member' else None
    if restore:
        # Only a disposable trial copy may contain staged inputs.
        try:
            if restore=='official':
                members.restore_official(ROOT/'inputs', project)
            else:
                shutil.copytree(ROOT/'inputs/pkg', project/('vendor' if restore=='blade' else 'pkg'))
            if restore=='blade':
                members.prepare_blade(project)
        except (OSError,ValueError,subprocess.SubprocessError):
            return dict(cold=baseline, original=baseline, trial=baseline, state='resolution-failed',
                        before=original, after=lock_id(project), resolution='member-overlap')
    if restore or (baseline['verdict'] == 'error' and baseline['category'] in ('lock-pin','offline-cache','dependency','unclassified')):
        seed(Path(env['BLOOD_PKG_CACHE']), env['BLOOD_PKG_OFFICIAL_REPO'])
    else:
        return dict(cold=baseline, original=baseline, trial=baseline, state='unchanged',
                    before=original, after=lock_id(project))
    if original:
        run([binary, 'pkg', 'fetch', '--offline'], project, env)
        if lock_id(project) != original:
            raise ValueError('fetch changed original lock')
        if not restore:
            shipped = check(project, binary, env)
    trial = check(project, binary, env) if restore else shipped
    state = 'restored' if restore else 'unchanged'
    reason = None
    if trial['verdict'] == 'error' and trial['category'] in ('lock-pin','offline-cache','dependency','unclassified'):
        command = 'update' if original else 'lock'
        result = run([binary, 'pkg', command, '--offline'], project, env)
        if result.returncode == 0:
            state = 'restored-refreshed' if restore else 'refreshed'
            trial = check(project, binary, env)
        else:
            state = 'restored-blocked' if restore else 'resolution-failed'
            # Retain a bounded reason, never third-party diagnostic text.
            detail = (result.stderr or '') + (result.stdout or '')
            if "official package '" in detail and 'not found in workspace.blood of fetched repository' in detail:
                reason = 'official-package-missing'
            elif 'unavailable offline' in detail:
                reason = 'mirror-missing'
            elif 'authority approval required' in detail:
                reason = 'authority-approval'
            elif any(mark in detail for mark in ('package.blood: ','workspace.blood: ','external dependency ','external FFI dependency ')):
                reason = 'manifest-refused'
    if restore=='official':
        blocker = staged_blocker(trial, project)
        if blocker:
            trial = dict(trial, verdict='error', category=blocker)
    final_lock = lock_id(project)
    return dict(cold=baseline, original=shipped, trial=trial, state=state,
                before=original, after=final_lock, resolution=reason)


if __name__ == '__main__':
    unpack('/source.tgz', ROOT / 'src')
    if sys.argv[1:] == ['--inputs']:
        print(run(['/tools/canary', 'inputs', str(ROOT / 'src')], ROOT, dict(os.environ), 30).stdout)
        sys.exit()
    if os.environ.get('RESTORE'):
        unpack('/members.tgz', ROOT / 'inputs')
    for version in sys.argv[1:]:
        try:
            print(json.dumps(measure(version)), flush=True)
        except (OSError, ValueError, KeyError, IndexError, subprocess.TimeoutExpired):
            print('null', flush=True)

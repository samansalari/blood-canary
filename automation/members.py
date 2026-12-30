"""Explicit, revision-specific data inputs. Never run project setup scripts."""
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import threading

SCAR = ('OxFrancesco/blotion','0ceb18a1d53da0a4cc0bb6bebe21515fe48d23ac')
BLADE = ('ryuzcorp/blade','f37fc78488e11eeb4e1d333d63848a1352f41073')
RECIPES = {
    SCAR: ('2d107f137191b2c89b36998034017627a48fbf34','svg xml color image noise verify'),
    BLADE: ('427981f4d5a53da52eaa1f70b75170bd23c2de46','bsqlite http tls'),
}
PATCHES = '482c89215f7a8de37f17a6467c8fa2430d22c60d25b52f142a8982d949e42e08'


def archive(sha, paths, folder, store=None):
    """members.tgz with `paths` of the official repository at `sha`. False if a path is no package there."""
    repo = (store or folder)/('official-'+sha)
    if not repo.exists():
        try:
            subprocess.run(['git','init','--bare','-q','--template=',repo],check=True)
            subprocess.run(['git','-C',repo,'fetch','--depth=1','-q',
                            'https://github.com/anomalyco/blood.git',sha],check=True,timeout=180)
        except subprocess.SubprocessError:
            shutil.rmtree(repo,ignore_errors=True)  # never read an empty store as "no such package"
            raise
    for path in paths:
        if subprocess.run(['git','-C',repo,'cat-file','-e',f'{sha}:{path}/package.blood'],
                          capture_output=True).returncode:
            return False
    subprocess.run(['git','-C',repo,'archive','--format=tar.gz','--prefix=blood/',
                    '-o',folder/'members.tgz',sha,*paths],check=True,timeout=60)
    return True


def stage(pair, folder):
    sha, packages = RECIPES[pair]
    archive(sha,['pkg/'+n for n in packages.split()],folder)


_official = threading.Lock()


def official(sha, paths, folder, store):
    """Stage absent members that are packages at the same paths in an official release."""
    try:
        with _official:  # one download of a release per shard
            return 'staged' if archive(sha,paths,folder,store) else 'not-official-packages'
    except subprocess.SubprocessError:
        return 'unavailable'


def restore_official(source, project):
    """Copy staged members into a disposable checkout. Never replaces a file the project ships."""
    for item in sorted(source.rglob('*')):
        target = project/item.relative_to(source)
        if item.is_dir():
            target.mkdir(exist_ok=True)
        elif target.exists():
            raise ValueError('staged member overlaps the checkout')
        else:
            shutil.copyfile(item,target)


def prepare_blade(project):
    # Equivalent to the data transformations in pinned scripts/deps.sh.
    vendor = project/'vendor'
    files = sorted((project/'patches').glob('*.patch'))
    digest = hashlib.sha256()
    for f in files:
        digest.update(f.name.encode()+b'\0'+f.read_bytes())
    if digest.hexdigest()!=PATCHES:
        raise ValueError('unexpected vendor patches')
    shutil.rmtree(vendor/'bsqlite/cabi')
    packages = ['bsqlite','tls','tls/io','http','http/tls']
    for name in packages:
        p = vendor/name/'package.blood'
        s = p.read_text()
        if name in ('bsqlite','tls'):
            s = s.replace('Dep { name: "verify" }','Dep { name: "verify", source: .Blood }')
        if name in ('http','tls','tls/io'):
            s = s.replace('"pkg/','"vendor/')
        if name in ('http','http/tls'):
            s = re.sub(r'Dep \{ name: "(html|schedule|verify)"',r'\g<0>, source: .Blood',s)
        p.write_text(s)
    for patch in files:
        subprocess.run(['patch','-s','-F0','-p1','--batch','--no-backup-if-mismatch'],
                       input=patch.read_bytes(),cwd=vendor,check=True,timeout=10)
    for name in ('tls','http'):
        for p in (vendor/name).rglob('*.blood'):
            s = p.read_text()
            if p.name=='package.blood':
                s = re.sub(r'name: "tls(\.io)?"',r'name: "keyless\1"',s)
            else:
                s = re.sub(r'^namespace tls\b','namespace keyless',s,flags=re.M)
                receivers = r'(state|scheme|host|port|target|listener|now_ms|server|write_ms|handshake_timeout_ms)'
                s = re.sub(r'(^|[^A-Za-z0-9_."/-])tls\.'+receivers+r'\b',r'\1TLS.\2',s,flags=re.M)
                s = re.sub(r'(^|[^A-Za-z0-9_."/-])tls\.([A-Za-z_])',r'\1keyless.\2',s,flags=re.M)
                s = re.sub(r'\bTLS\.'+receivers+r'\b',r'tls.\1',s)
            p.write_text(s)

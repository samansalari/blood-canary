"""One disposable offline container per project. No repository scripts or tests.

Every compiler gets a cell that names each phase it reached, how the phase ended and the
lock digest before and after, also when a phase fails or the time budget runs out.
"""
import hashlib
import http.server
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse

ROOT = Path('/job')
MIRRORS = Path('/mirrors')
MEMBERS = Path('/members')
CHECK_SECONDS = 420     # one check of the largest pinned workspace, with room to spare
WORKER_SECONDS = 1800   # the whole container; scan.py stops it shortly after
DETAIL = 400            # characters of diagnostic text kept per phase
# Checks that ended for a reason no lock refresh can change.
FINAL = ('toolchain', 'timeout', 'resource', 'process', 'manifest-policy', 'invalid-output')
started = time.monotonic()


class Halt(Exception):
    """A phase could not finish. The cell keeps what was learned before it."""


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
    left = WORKER_SECONDS - (time.monotonic() - started) - 15
    if left < 10:
        raise Halt('budget')
    return subprocess.run(args, cwd=cwd, env=env, capture_output=True,
                          text=True, errors='replace', timeout=min(timeout, left))


def tidy(text, project):
    """Compiler text without container paths, on one line, cut to a fixed length."""
    text = text.replace(str(project) + '/', '').replace(str(project), '.')
    text = re.sub(r'/(?:job|tmp|tools|mirrors|members)\b[^\s\'":]*', '<path>', text)
    return ' '.join(text.split())[:DETAIL]


def check(project, binary, env):
    p = run(['/tools/canary', 'json', str(project), binary], project,
            dict(env, CANARY_TIMEOUT=str(CHECK_SECONDS)), CHECK_SECONDS + 30)
    return json.loads(p.stdout)['rows'][0]


def lock_id(directory):
    lock = directory / 'package.lock'
    return hashlib.sha256(lock.read_bytes()).hexdigest() if lock.is_file() else None


def locked(directory):
    """Name to (ref, commit) for the canonical LockedDep blocks of a lockfile."""
    lock, deps, name = directory / 'package.lock', {}, None
    if not lock.is_file():
        return deps
    for line in lock.read_text(errors='replace').splitlines()[:20000]:
        key, _, value = line.strip().partition(': ')
        value = value.strip('"')
        if key == 'name':
            name = value
            deps[name] = ['', '']
        elif name and key in ('ref', 'commit'):
            deps[name][key == 'commit'] = value
    return deps


def lock_changes(before, after):
    """What a refresh did, limited to well-formed names, refs and commits."""
    safe = lambda ref, commit: (bool(re.fullmatch(r'(refs/[\w./-]{1,80})?', ref))
                                and bool(re.fullmatch('([0-9a-f]{40})?', commit)))
    changes = []
    for name in sorted(set(before) | set(after)):
        old, new = before.get(name, ['', '']), after.get(name, ['', ''])
        if old != new and re.fullmatch(r'[\w.-]{1,64}', name) and safe(*old) and safe(*new):
            changes.append(dict(name=name, ref=[old[0], new[0]], commit=[old[1], new[1]]))
    return changes[:200]


def restore(project):
    """Copy reviewed, pinned workspace members the snapshot lacks. Regular files only."""
    listing, done = MEMBERS / '.restore', []
    if not listing.is_file():
        return done
    inside = project.resolve()
    for relative in listing.read_text().split():
        source, target = MEMBERS / relative, project / relative
        if target.exists() or inside not in target.resolve().parents:
            continue
        for path in sorted(source.rglob('*')):
            if path.is_symlink() or not (path.is_file() or path.is_dir()):
                raise ValueError('unsupported member entry')
            if path.is_file():
                out = target / path.relative_to(source)
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, out)
        done.append(relative)
    return done


class GitHttp(http.server.BaseHTTPRequestHandler):
    """Loopback smart-HTTP for the reviewed mirrors, addressed by their original host and path."""

    def log_message(self, *args):
        pass

    def do_GET(self):
        path, _, query = self.path.partition('?')
        host = self.headers.get('Host', '').split(':')[0]
        length = int(self.headers.get('Content-Length') or 0)
        if not re.fullmatch(r'[\w.-]+', host) or '..' in path or length > 8_000_000:
            return self.send_error(400)
        env = dict(PATH=os.environ['PATH'], GIT_PROJECT_ROOT=str(MIRRORS / host), GIT_HTTP_EXPORT_ALL='1',
                   REQUEST_METHOD=self.command, PATH_INFO=urllib.parse.unquote(path), QUERY_STRING=query,
                   CONTENT_TYPE=self.headers.get('Content-Type', ''), CONTENT_LENGTH=str(length),
                   HTTP_CONTENT_ENCODING=self.headers.get('Content-Encoding', ''),
                   GIT_PROTOCOL=self.headers.get('Git-Protocol', ''), REMOTE_ADDR='127.0.0.1',
                   GIT_CONFIG_COUNT='3', GIT_CONFIG_KEY_0='safe.directory', GIT_CONFIG_VALUE_0='*',
                   GIT_CONFIG_KEY_1='uploadpack.allowFilter', GIT_CONFIG_VALUE_1='true',
                   GIT_CONFIG_KEY_2='uploadpack.allowAnySHA1InWant', GIT_CONFIG_VALUE_2='true')
        reply = subprocess.run(['git', 'http-backend'], input=self.rfile.read(length), env=env,
                               capture_output=True, timeout=120).stdout
        head, _, body = reply.partition(b'\r\n\r\n')
        fields = [line.partition(': ')[::2] for line in head.decode('latin-1').split('\r\n') if line]
        status = next((int(v.split()[0]) for k, v in fields if k == 'Status'), 200 if fields else 502)
        self.send_response(status)
        for key, value in fields:
            if key != 'Status':
                self.send_header(key, value)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = do_GET


def serve_mirrors(scratch):
    """Answer for the mirrored hosts on loopback with a certificate made for this container only.

    The package manager drops ambient Git configuration, so a URL rewrite cannot reach it. The
    container resolves each mirrored host to 127.0.0.1 and trusts only this certificate.
    """
    hosts = sorted(p.name for p in MIRRORS.iterdir() if p.is_dir()) if MIRRORS.is_dir() else []
    if not hosts:
        return {}
    cert, key = scratch / 'mirror.pem', scratch / 'mirror.key'
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1',
                    '-nodes', '-days', '2', '-subj', '/CN=canary-mirror', '-keyout', key, '-out', cert,
                    '-addext', 'subjectAltName=' + ','.join('DNS:' + h for h in hosts)],
                   check=True, capture_output=True, timeout=30)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 443), GitHttp)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return {'GIT_SSL_CAINFO': str(cert)}


def measure(version, extra):
    project = ROOT / version
    binary = '/tools/' + version + '/blood'
    env = dict(os.environ, BLOOD_TOOLCHAIN='local', BLOOD_TOOLCHAIN_AUTO='0',
               BLOOD_PKG_CACHE=str(ROOT / ('cache-' + version)),
               BLOOD_PKG_OFFICIAL_REPO='/tools/upstream.git', **extra)
    cell = dict(version=version, compiler='', cold=None, original=None, trial=None, state='unchanged',
                before=None, after=None, changes=[], restored=[], phases=[], failure=None)

    def phase(name, action):
        """Run one step and record how it ended, whatever happens."""
        entry = dict(phase=name, exit=None, seconds=0.0, detail='')
        cell['phases'].append(entry)
        begin = time.monotonic()
        try:
            result = action()
        except subprocess.TimeoutExpired:
            entry['detail'] = 'timed out'
            raise Halt(name)
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            entry['detail'] = type(error).__name__
            raise Halt(name)
        finally:
            entry['seconds'] = round(time.monotonic() - begin, 1)
        if isinstance(result, subprocess.CompletedProcess):
            entry['exit'] = result.returncode
            entry['detail'] = tidy(result.stderr or result.stdout, project)
        elif isinstance(result, dict):     # one canary row
            entry['exit'] = {'pass': 0, 'fail': 1}.get(result['verdict'], 2)
            entry['detail'] = tidy(str(result['evidence']), project)
            entry['category'] = result['category']
        return result

    try:
        phase('copy', lambda: shutil.copytree(ROOT / 'src', project))
        cell['before'] = lock_id(project)
        shipped_lock = locked(project)
        identity = phase('identify', lambda: run([binary, '--version'], project, env, 30))
        cell['compiler'] = identity.stdout.strip()[:80] if identity.returncode == 0 else ''
        cell['cold'] = cell['original'] = cell['trial'] = phase('cold', lambda: check(project, binary, env))
        if cell['cold']['verdict'] == 'error' and cell['before'] and cell['cold']['category'] not in FINAL:
            # First the exact shipped lock: fetch what it names and check again.
            fetched = phase('fetch', lambda: run([binary, 'pkg', 'fetch'], project, env, 120))
            if lock_id(project) != cell['before']:
                cell['phases'][-1]['detail'] = 'fetch changed the shipped lock'
                raise Halt('fetch')
            if fetched.returncode == 0:
                cell['original'] = cell['trial'] = phase('original', lambda: check(project, binary, env))
        if cell['trial']['verdict'] == 'error' and cell['trial']['category'] not in FINAL:
            # Only now may this disposable copy differ from the snapshot.
            cell['restored'] = phase('restore', lambda: restore(project))
            if cell['restored']:
                cell['state'] = 'restored'
                cell['trial'] = phase('restored', lambda: check(project, binary, env))
        if cell['trial']['verdict'] == 'error' and cell['trial']['category'] not in FINAL + ('missing-member',):
            command = 'update' if cell['before'] else 'lock'
            if phase(command, lambda: run([binary, 'pkg', command], project, env, 180)).returncode == 0:
                cell['state'] = 'restored-refreshed' if cell['restored'] else 'refreshed'
                cell['trial'] = phase('trial', lambda: check(project, binary, env))
            elif not cell['restored']:
                cell['state'] = 'resolution-failed'
        cell['changes'] = lock_changes(shipped_lock, locked(project))
    except Halt as halt:
        cell['failure'] = str(halt)
    finally:
        try:
            cell['after'] = lock_id(project)
        except OSError:
            cell['failure'] = cell['failure'] or 'lock'
        for scratch in (project, Path(env['BLOOD_PKG_CACHE'])):
            shutil.rmtree(scratch, ignore_errors=True)
        if project.exists():
            cell['phases'].append(dict(phase='cleanup', exit=None, seconds=0.0, detail='scratch left behind'))
    return cell


if __name__ == '__main__':
    try:
        unpack('/source.tgz', ROOT / 'src')
        extra = serve_mirrors(Path(os.environ.get('TMPDIR', '/tmp')))
    except (OSError, ValueError, subprocess.SubprocessError, tarfile.TarError) as error:
        print(json.dumps(dict(failure='setup', detail=type(error).__name__)), flush=True)
        sys.exit(0)
    for version in sys.argv[1:]:
        print(json.dumps(measure(version, extra)), flush=True)

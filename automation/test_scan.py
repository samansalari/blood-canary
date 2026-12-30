import unittest
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
import json
import os
import subprocess
import members
import scan
import worker
from scan import plan, PIN, BUILDER
from report import clean, report, stats, provenance

SHA = '0123456789abcdef0123456789abcdef01234567'


def git(*args, cwd=None):
    env = dict(os.environ, GIT_AUTHOR_NAME='t', GIT_AUTHOR_EMAIL='t@example.invalid',
               GIT_COMMITTER_NAME='t', GIT_COMMITTER_EMAIL='t@example.invalid')
    return subprocess.check_output(['git',*args],cwd=cwd,text=True,env=env).strip()


def release(number):
    v='0.0.'+str(number)
    return dict(tag_name='v'+v, draft=False, prerelease=False, assets=[
        dict(name='blood-'+v+'-linux-x86_64.tar.gz', digest='sha256:'+BUILDER)])


class LocalLimits(unittest.TestCase):
    def test_failed_attempts_count_against_mirror_limit(self):
        deps = [(f"https://github.com/example/r{i}", SHA, "") for i in range(4)]
        with tempfile.TemporaryDirectory() as root, patch.object(scan, "MIRRORS", 2), \
             patch.object(scan, "fetch", return_value="unavailable") as fetch, \
             patch("subprocess.check_output", return_value="a" * 64):
            path = Path(root)
            result = scan.mirrors(path, "example/project", path, path, deps)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual([r["status"] for r in result], ["unavailable"] * 2 + ["too-many"] * 2)


class LockProvenance(unittest.TestCase):
    def test_measure_records_actual_lock_before_cleanup(self):
        blocked = {'verdict': 'error', 'category': 'lock-pin'}
        accepted = {'verdict': 'pass', 'category': 'none'}

        def resolve(args, project, env):
            if args[-2:] == ['update','--offline']:
                (project / 'package.lock').write_bytes(b'updated')
            return CompletedProcess(args, 0)

        for outcomes, expected in [([accepted], b'original'),
                                   ([blocked, blocked, accepted], b'updated')]:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root / 'src').mkdir()
                lock = root / 'src/package.lock'
                lock.write_bytes(b'original')
                with patch.object(worker, 'seed'), patch.object(worker, 'ROOT', root), patch.object(worker, 'check', side_effect=outcomes), patch.object(worker, 'run', side_effect=resolve):
                    cell = worker.measure(PIN)
                self.assertEqual(cell['before'], hashlib.sha256(b'original').hexdigest())
                self.assertEqual(cell['after'], hashlib.sha256(expected).hexdigest())
                self.assertEqual(lock.read_bytes(), b'original')
                self.assertFalse((root / PIN).exists())


    def test_staged_sources_are_trial_only(self):
        blocked = dict(version=PIN, verdict='error', category='missing-member', evidence='', elapsed_ms=0)
        passed = dict(blocked, verdict='pass',category='none')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'src').mkdir()
            folder = root/'inputs/pkg/svg'
            folder.mkdir(parents=True)
            (folder/'package.blood').write_text('fixture')
            def inspect(path, *args):
                return passed if (path/'pkg/svg/package.blood').exists() else blocked
            with patch.object(worker,'ROOT',root), patch.dict(worker.os.environ,RESTORE='scar'), patch.object(
                    worker,'seed'), patch.object(worker,'check',side_effect=inspect):
                cell = worker.measure(PIN)
            self.assertEqual(cell['cold'],blocked)
            self.assertEqual(cell['original'],blocked)
            self.assertEqual(cell['trial'],passed)
            self.assertFalse((root/'src/pkg').exists())
            self.assertIn('staged',report('r',[PIN],[cell],'trial')['rows'][0]['evidence'])

    def test_refuse_unreviewed_patch_set(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError,'unexpected vendor patches'):
                worker.members.prepare_blade(Path(tmp))

    def test_cleanup_on_exception(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'src').mkdir()
            with patch.object(worker,'ROOT',root), patch.object(worker,'check',side_effect=ValueError):
                with self.assertRaises(ValueError):
                    worker.measure(PIN)
            self.assertEqual(list(root.iterdir()),[root/'src'])

    def test_worker_refuses_changed_shipped_lock(self):
        def fetch(args, project, env):
            self.assertEqual(args[-2:],['fetch','--offline'])
            (project/'package.lock').write_text('changed')
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/'src').mkdir()
            (root/'src'/'package.lock').write_text('original')
            with patch.object(worker,'ROOT',root), patch.object(worker,'seed'), patch.object(
                    worker,'check',return_value=dict(verdict='error',category='offline-cache')), patch.object(worker,'run',side_effect=fetch):
                with self.assertRaisesRegex(ValueError,'fetch changed original lock'):
                    worker.measure(PIN)
            self.assertEqual((root/'src'/'package.lock').read_text(),'original')


class LockMirrors(unittest.TestCase):
    """Dependencies a project's own lock pins, staged from a local stand-in for the remote."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.origin, self.store, self.out, self.tools = (root/n for n in ('origin','store','out','tools'))
        for d in (self.origin, self.store, self.out, self.tools):
            d.mkdir()
        git('init','-q','-b','main',cwd=self.origin)
        (self.origin/'package.blood').write_text('fixture')
        git('add','.',cwd=self.origin)
        git('commit','-q','-m','one',cwd=self.origin)
        self.sha = git('rev-parse','HEAD',cwd=self.origin)
        tool = self.tools/'canary'
        tool.write_text('#!/usr/bin/env python3\nimport hashlib,sys\nprint(hashlib.sha256(sys.argv[2].encode()).hexdigest())\n')
        tool.chmod(0o755)
        scan._fetched.clear()
        scan._refs.clear()

        def fetch(store, url, sha, key):
            if 'gone' in url:
                return 'unavailable'
            if not (store/(key+'.git')).exists():
                git('clone','-q','--bare',str(self.origin),str(store/(key+'.git')))
            return None
        for p in (patch.object(scan,'fetch',side_effect=fetch),
                  patch.object(Path,'read_text',return_value='')):  # no reviewed entries
            p.start()
            self.addCleanup(p.stop)

    def stage(self, locked, moved=False):
        with patch.object(scan,'confirmed',return_value=not moved):
            return scan.mirrors(self.out,'o/p',self.tools,self.store,locked)

    def test_locked_revision_is_staged_with_its_ref_and_recorded(self):
        url = 'https://github.com/o/dep.git'
        record = self.stage([(url,self.sha,'refs/tags/v1'),(url,self.sha,'refs/tags/v1')])
        self.assertEqual(len(record),1)
        entry = record[0]
        self.assertEqual((entry['status'],entry['origin'],entry['commit'],entry['ref']),
                         ('mirrored','lock',self.sha,'refs/tags/v1'))
        self.assertEqual(entry['tree'],git('rev-parse',self.sha+'^{tree}',cwd=self.origin))
        mirror = self.out/(hashlib.sha256(url.encode()).hexdigest()+'.git')
        self.assertEqual(git('-C',str(mirror),'rev-parse','refs/tags/v1'),self.sha)
        self.assertEqual(git('-C',str(mirror),'rev-parse','HEAD'),self.sha)
        self.assertFalse((mirror/'hooks').exists())

    def test_unsafe_or_unreproducible_revisions_are_not_staged(self):
        record = self.stage([
            ('https://gitlab.com/o/dep',self.sha,''),
            ('https://github.com/o/../dep',self.sha,''),
            ('https://github.com/o/gone',self.sha,''),
        ])
        self.assertEqual([e['status'] for e in record],['host-not-allowed','host-not-allowed','unavailable'])
        moved = self.stage([('https://github.com/o/tagged',self.sha,'refs/tags/v2')],moved=True)
        self.assertEqual(moved[0]['status'],'ref-moved')
        # A branch is held at the commit the lock pins, whatever the branch names today.
        held = self.stage([('https://github.com/o/branch',self.sha,'refs/heads/dev')],moved=True)
        self.assertEqual(held[0]['status'],'mirrored')
        self.assertEqual([p.name for p in self.out.iterdir() if p.name != 'official.git'],
                         [hashlib.sha256(b'https://github.com/o/branch').hexdigest()+'.git'])

    def test_count_is_bounded(self):
        with patch.object(scan,'MIRRORS',2):
            record = self.stage([(f'https://github.com/o/d{i}',self.sha,'') for i in range(4)])
        self.assertEqual([e['status'] for e in record],['mirrored','mirrored','too-many','too-many'])

    def test_official_revisions_travel_apart_from_the_release_mirror(self):
        record = self.stage([('https://github.com/anomalyco/blood.git',self.sha,'refs/tags/v0.0.25'),
                             ('https://github.com/AnomalyCo/blood',self.sha,'')])
        self.assertEqual([e['status'] for e in record],['mirrored','mirrored'])
        self.assertEqual([p.name for p in self.out.iterdir()],['official.git'])
        self.assertEqual(git('-C',str(self.out/'official.git'),'rev-parse','refs/tags/v0.0.25'),self.sha)
        self.assertEqual(git('-C',str(self.out/'official.git'),'rev-parse','refs/canary/'+self.sha),self.sha)

    def test_fetch_is_data_only_and_cached(self):
        scan._fetched.clear()
        calls = []
        def run(args, **kw):
            calls.append(args)
            if 'fetch' in args:
                raise subprocess.CalledProcessError(128,args,stderr='fatal: remote error')
            return CompletedProcess(args,0)
        patch.stopall()
        with patch.object(scan.subprocess,'run',side_effect=run):
            self.assertEqual(scan.fetch(self.store,'https://github.com/o/x',SHA,'k'),'unavailable')
            self.assertEqual(scan.fetch(self.store,'https://github.com/o/x',SHA,'k'),'unavailable')
        fetches = [c for c in calls if 'fetch' in c]
        self.assertEqual(len(fetches),1)
        line = ' '.join(map(str,fetches[0]))
        for flag in ('protocol.allow=never','protocol.https.allow=always','fetch.fsckObjects=true',
                     '--depth=1','--no-tags','--no-recurse-submodules'):
            self.assertIn(flag,line)
        self.assertIn('--template=',' '.join(map(str,calls[0])))
        for stderr, expected in [('fatal: fetch-pack: invalid index-pack output','too-large'),
                                 ('error: fsck error in packed object\nfatal: fetch-pack: invalid index-pack output','unavailable')]:
            scan._fetched.clear()
            failure = subprocess.CalledProcessError(128,'git',stderr=stderr)
            with patch.object(scan.subprocess,'run',side_effect=[CompletedProcess([],0),CompletedProcess([],0),failure]):
                self.assertEqual(scan.fetch(self.store,'https://github.com/o/big',SHA,'big'),expected)


class Inputs(unittest.TestCase):
    def test_declared_inputs_are_validated_again_outside_the_sandbox(self):
        raw = dict(schema=1,toolchain='0.0.25',patches=False,
                   absent=['pkg/abi','../etc','-x','a//b','ok/sub.dir','./.tool/web','a/./b','.',5],
                   mirrors=[dict(url='https://github.com/o/a',commit=SHA,ref=''),
                            dict(url='https://github.com/o/b',commit='abc',ref=''),
                            dict(url='https://github.com/o/c',commit=SHA,ref='refs/pull/1/head'),
                            dict(url='https://github.com/o/d',commit=SHA,ref='refs/heads/a/../b'),
                            dict(url='https://github.com/o/e',commit=SHA,ref='refs/tags/v1.0')])
        known = scan.facts(json.dumps(raw))
        self.assertEqual(known['mirrors'],[('https://github.com/o/a',SHA,''),('https://github.com/o/e',SHA,'refs/tags/v1.0')])
        self.assertEqual(known['absent'],['pkg/abi','ok/sub.dir','.tool/web'])
        self.assertTrue(known['dropped'])
        self.assertEqual(scan.facts(json.dumps(dict(raw,toolchain='latest',absent=[])))['toolchain'],'')
        for bad in ('{}','[]','x'*200_001,json.dumps(dict(raw,mirrors=[dict(url=1)]))):
            with self.assertRaises((ValueError,KeyError,TypeError)):
                scan.facts(bad)

    def test_release_tags_prefer_the_commit_behind_an_annotated_tag(self):
        listing = f"{'a'*40}\trefs/tags/v0.0.25\n{'b'*40}\trefs/tags/v0.0.25^{{}}\n{'c'*40}\trefs/tags/v0.0.26\n{'d'*40}\trefs/tags/v1.0-rc\n"
        with patch.object(scan.subprocess,'check_output',return_value=listing):
            self.assertEqual(scan.releases(),{'0.0.25':'b'*40,'0.0.26':'c'*40})


class Members(unittest.TestCase):
    """Absent workspace members are staged only when the project's own pin identifies them."""
    KNOWN = dict(mirrors=[],absent=['pkg/abi'],toolchain='0.0.25',patches=False,dropped=False)

    def supply(self, repo='o/p', tags=None, outcome='staged', **changes):
        with tempfile.TemporaryDirectory() as tmp, patch.object(scan.members,'official',return_value=outcome) as fetch:
            record = scan.supply(repo,SHA,dict(self.KNOWN,**changes),{'0.0.25':'f'*40} if tags is None else tags,Path(tmp),Path(tmp))
        return record, fetch

    def test_pinned_release_supplies_absent_official_packages(self):
        record, fetch = self.supply()
        self.assertEqual((record['status'],record['restore'],record['commit'],record['origin']),
                         ('staged','official','f'*40,'toolchain-pin'))
        self.assertEqual(fetch.call_args.args[:2],('f'*40,['pkg/abi']))

    def test_anything_short_of_a_determined_source_stages_nothing(self):
        for changes, tags, outcome, status in [
                (dict(toolchain=''),None,'staged','no-toolchain-pin'),
                (dict(),{},'staged','no-toolchain-pin'),
                (dict(patches=True),None,'staged','patched-checkout'),
                (dict(dropped=True),None,'staged','unsafe-member-path'),
                (dict(),None,'not-official-packages','not-official-packages'),
                (dict(),None,'unavailable','unavailable')]:
            with self.subTest(status=status):
                record, fetch = self.supply(tags=tags,outcome=outcome,**changes)
                self.assertEqual(record['status'],status)
                self.assertNotIn('restore',record)
                self.assertEqual(fetch.called,status in ('not-official-packages','unavailable'))
        self.assertIsNone(self.supply(absent=[])[0])
        self.assertEqual(self.supply(absent=[],dropped=True)[0]['status'],'unsafe-member-path')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(scan.supply('o/p',SHA,None,{},Path(tmp),Path(tmp)))

    def test_a_staged_rejection_needs_a_passing_control(self):
        def cell(verdict, state='restored', category='ownership', **more):
            row = dict(version=PIN,verdict=verdict,category='none' if verdict=='pass' else category,evidence='',elapsed_ms=1)
            return dict(dict(original=row,trial=row,state=state),**more)
        def judge(*cells):
            staged = dict(status='staged',origin='toolchain-pin')
            scan.control(list(cells),staged)
            return staged['control'], [(c['trial']['verdict'],c['trial']['category']) if c else None for c in cells]
        self.assertEqual(judge(cell('pass'),cell('fail'),None),
                         ('passed',[('pass','none'),('fail','ownership'),None]))
        self.assertEqual(judge(cell('fail'),cell('error',category='member-rejected')),
                         ('none',[('error','member-unverified'),('error','member-rejected')]))
        blocked = cell('error','restored-blocked','dependency',resolution='manifest-refused')
        self.assertEqual(judge(blocked),('none',[('error','member-unverified')]))
        self.assertIsNone(blocked['resolution'])
        # A row that needed no staging is not part of the staged experiment.
        self.assertEqual(judge(cell('pass','unchanged'),cell('fail')),
                         ('none',[('pass','none'),('error','member-unverified')]))
        self.assertEqual(judge(cell('fail','unchanged'),cell('pass')),
                         ('passed',[('fail','ownership'),('pass','none')]))

    def test_a_reviewed_recipe_takes_precedence(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(scan.members,'stage') as stage:
            record = scan.supply(*members.SCAR,dict(self.KNOWN),{'0.0.25':'f'*40},Path(tmp),Path(tmp))
        self.assertEqual((record['origin'],record['restore']),('reviewed','scar'))
        stage.assert_called_once()

    def test_official_archive_requires_a_package_at_every_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin = root/'origin'
            (origin/'pkg/abi').mkdir(parents=True)
            (origin/'pkg/abi/package.blood').write_text('abi')
            (origin/'pkg/notes').mkdir()
            (origin/'pkg/notes/readme').write_text('x')
            git('init','-q','-b','main',cwd=origin)
            git('add','.',cwd=origin)
            git('commit','-q','-m','one',cwd=origin)
            sha = git('rev-parse','HEAD',cwd=origin)
            git('clone','-q','--bare',str(origin),str(root/('official-'+sha)))
            self.assertEqual(members.official(sha,['pkg/abi','pkg/notes'],root,root),'not-official-packages')
            self.assertFalse((root/'members.tgz').exists())
            self.assertEqual(members.official(sha,['pkg/abi'],root,root),'staged')
            worker.unpack(root/'members.tgz',(root/'inputs').resolve())
            self.assertEqual((root/'inputs/pkg/abi/package.blood').read_text(),'abi')

    def test_failed_download_is_not_remembered_as_a_missing_package(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(
                members.subprocess,'run',side_effect=subprocess.CalledProcessError(128,'git')):
            self.assertEqual(members.official(SHA,['pkg/abi'],Path(tmp),Path(tmp)),'unavailable')
            self.assertFalse((Path(tmp)/('official-'+SHA)).exists())

    def test_staged_members_never_replace_project_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, project = Path(tmp)/'inputs', Path(tmp)/'project'
            (source/'pkg/ui/app').mkdir(parents=True)
            (source/'pkg/ui/package.blood').write_text('ui')
            (source/'pkg/ui/app/package.blood').write_text('app')
            (project/'pkg').mkdir(parents=True)
            (project/'pkg/own.blood').write_text('own')
            members.restore_official(source,project)
            self.assertEqual((project/'pkg/ui/app/package.blood').read_text(),'app')
            self.assertEqual((project/'pkg/own.blood').read_text(),'own')
            with self.assertRaisesRegex(ValueError,'overlaps'):
                members.restore_official(source,project)

    def test_a_rejection_inside_a_staged_member_does_not_judge_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'src/app').mkdir(parents=True)
            (root/'src/app/main.blood').write_text('own')
            (root/'inputs/pkg/ui').mkdir(parents=True)
            (root/'inputs/pkg/ui/package.blood').write_text('fixture')
            (root/'inputs/pkg/ui/view.blood').write_text('staged')
            blocked = dict(version=PIN, verdict='error', category='missing-member', evidence='', elapsed_ms=0)
            def judged(where):
                found = dict(blocked, verdict='fail', category='ownership',
                             evidence=f'[access] rejected view_escapes: x (a.b) at {where}:3:9 (expr 2)')
                with patch.object(worker,'ROOT',root), patch.dict(worker.os.environ,RESTORE='official'), patch.object(
                        worker,'seed'), patch.object(worker,'check',side_effect=[blocked,found]):
                    trial = worker.measure(PIN)['trial']
                return trial['verdict'], trial['category']
            self.assertEqual(judged('pkg/ui/view.blood'),('error','member-rejected'))
            self.assertEqual(judged(str(root/PIN/'pkg/ui/view.blood')),('error','member-rejected'))
            refused = dict(blocked, verdict='fail', category='manifest-schema',
                           evidence=f"{root/PIN}/pkg/ui/package.blood: 4:9: Grant needs a field 'source'")
            with patch.object(worker,'ROOT',root), patch.dict(worker.os.environ,RESTORE='official'), patch.object(
                    worker,'seed'), patch.object(worker,'check',side_effect=[blocked,refused]):
                self.assertEqual(worker.measure(PIN)['trial']['category'],'member-rejected')
            self.assertEqual(judged('app/main.blood'),('fail','ownership'))
            self.assertEqual(judged('../inputs/pkg/ui/view.blood'),('error','member-unverified'))
            self.assertEqual(judged('unknown.blood'),('error','member-unverified'))
            self.assertEqual(judged('/cache/app/main.blood'),('error','member-unverified'))
            self.assertEqual(worker.staged_blocker(dict(verdict='fail',evidence='unsupported'),root/PIN),
                             'member-unverified')

    def test_official_members_are_trial_only(self):
        blocked = dict(version=PIN, verdict='error', category='missing-member', evidence='', elapsed_ms=0)
        passed = dict(blocked, verdict='pass',category='none')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'src').mkdir()
            (root/'inputs/pkg/abi').mkdir(parents=True)
            (root/'inputs/pkg/abi/package.blood').write_text('fixture')
            def inspect(path, *args):
                return passed if (path/'pkg/abi/package.blood').exists() else blocked
            with patch.object(worker,'ROOT',root), patch.dict(worker.os.environ,RESTORE='official'), patch.object(
                    worker,'seed'), patch.object(worker,'check',side_effect=inspect):
                cell = worker.measure(PIN)
            self.assertEqual((cell['cold'],cell['original'],cell['trial']),(blocked,blocked,passed))
            self.assertEqual(cell['state'],'restored')
            self.assertFalse((root/'src/pkg').exists())
            # An overlap is reported, never resolved by overwriting.
            (root/'src/pkg/abi').mkdir(parents=True)
            (root/'src/pkg/abi/package.blood').write_text('theirs')
            with patch.object(worker,'ROOT',root), patch.dict(worker.os.environ,RESTORE='official'), patch.object(
                    worker,'seed'), patch.object(worker,'check',return_value=blocked):
                cell = worker.measure(PIN)
            self.assertEqual((cell['state'],cell['resolution'],cell['trial']),('resolution-failed','member-overlap',blocked))


class Reasons(unittest.TestCase):
    """Every inconclusive trial row names why its input was not supplied. No reason makes a verdict."""
    RAW = dict(version=PIN, verdict='error', category='lock-pin', elapsed_ms=1, evidence='')

    def trial(self, **cell):
        full = dict(dict(original=self.RAW,trial=self.RAW,state='resolution-failed'),**cell)
        self.assertEqual(report('r',[PIN],[full],'original')['rows'][0]['category'],full['original']['category'])
        row = report('r',[PIN],[full],'trial')['rows'][0]
        self.assertEqual(row['verdict'],'error')
        return row['category']

    def test_mirror_reasons(self):
        def given(*statuses, inspected=True):
            return dict(inspected=inspected,members=None,
                        mirrors=[dict(url='u',commit=SHA,ref=None,origin='lock',status=s) for s in statuses])
        for statuses, expected in [(('mirrored','host-not-allowed'),'mirror-host'),(('too-many',),'mirror-limit'),
                                   (('too-large',),'mirror-limit'),(('ref-moved',),'mirror-ref-moved'),
                                   (('timeout',),'mirror-unavailable'),(('unavailable',),'mirror-unavailable'),
                                   (('mirrored',),'mirror-unlocked'),((),'mirror-unlocked')]:
            self.assertEqual(self.trial(resolution='mirror-missing',inputs=given(*statuses)),expected)
        self.assertEqual(self.trial(resolution='mirror-missing',inputs=given(inspected=False)),'mirror-missing')
        self.assertEqual(self.trial(resolution='mirror-missing'),'mirror-missing')

    def test_resolution_and_member_reasons(self):
        for reason in ('official-package-missing','authority-approval','manifest-refused','member-overlap'):
            self.assertEqual(self.trial(resolution=reason),reason)
        absent = dict(self.RAW,category='missing-member')
        for status, expected in [('no-toolchain-pin','member-unpinned'),('not-official-packages','member-not-official'),
                                 ('patched-checkout','member-patched'),('unsafe-member-path','member-not-official'),
                                 ('unavailable','member-unavailable')]:
            given = dict(inspected=True,mirrors=[],members=dict(status=status))
            self.assertEqual(self.trial(original=absent,trial=absent,state='unchanged',inputs=given),expected)
        self.assertEqual(self.trial(original=absent,trial=absent,state='unchanged'),'missing-member')

    def test_a_reason_never_replaces_a_verdict(self):
        given = dict(inspected=True,mirrors=[dict(status='host-not-allowed')],members=dict(status='no-toolchain-pin'))
        for verdict in ('pass','fail'):
            row = dict(self.RAW,verdict=verdict,category='none' if verdict=='pass' else 'syntax')
            cell = dict(original=row,trial=row,state='resolution-failed',resolution='mirror-missing',inputs=given)
            out = report('r',[PIN],[cell],'trial')['rows'][0]
            self.assertEqual((out['verdict'],out['category']),(verdict,row['category']))

    def test_package_manager_refusals_are_named(self):
        blocked = dict(verdict='error', category='lock-pin')
        for text, expected in [('pkg: authority approval required (no files modified)','authority-approval'),
                               ('pkg: /job/p/package.blood: dependency x requires capability y','manifest-refused'),
                               ('pkg: external dependency ui cannot shadow local workspace member','manifest-refused'),
                               ('pkg: Git mirror unavailable offline for https://x','mirror-missing'),
                               ('pkg: something new',None)]:
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/'src').mkdir()
                (root/'src/package.lock').write_text('lock')
                def resolve(args, project, env):
                    failed = args[-2:] == ['update','--offline']
                    return CompletedProcess(args,int(failed),stdout='',stderr=text if failed else '')
                with patch.object(worker,'ROOT',root), patch.object(worker,'seed'), patch.object(
                        worker,'check',return_value=blocked), patch.object(worker,'run',side_effect=resolve):
                    cell = worker.measure(PIN)
                self.assertEqual((cell['state'],cell['resolution']),('resolution-failed',expected))

    def test_provenance_keeps_only_projects_that_were_given_something(self):
        given = dict(inspected=True,mirrors=[dict(url='https://github.com/o/d',commit=SHA,status='mirrored')],members=None)
        merged = {'a/b':[None,dict(inputs=given)],'c/d':[dict(inputs=dict(inspected=True,mirrors=[],members=None))],'e/f':[None]}
        self.assertEqual(provenance(merged),{'a/b':dict(mirrors=given['mirrors'],members=None)})


class Scan(unittest.TestCase):
    def test_local_preparation_rejects_wrong_digest(self):
        import scan
        with tempfile.TemporaryDirectory() as tmp:
            versions = plan([release(n) for n in (24,25,26)],[])
            def download(url, dest, limit):
                self.assertIn('v0.0.24',url)
                dest.write_bytes(b'wrong compiler')
            with patch.object(scan,'download',download), patch('subprocess.run') as command:
                with self.assertRaisesRegex(ValueError,'checksum'):
                    scan.prepare(Path(tmp),versions)
                command.assert_not_called()

    def test_backlog_and_noop(self):
        releases=[release(n) for n in range(28,23,-1)]
        self.assertEqual(list(plan(releases,[])),['0.0.24','0.0.25','0.0.26'])
        self.assertEqual(list(plan(releases,[PIN]))[-1],'0.0.27')
        seen=[r['tag_name'][1:] for r in releases]
        self.assertEqual(plan(releases,seen),{})
        self.assertEqual(list(plan(releases,seen,True))[-1],'0.0.28')

    def test_ineligible(self):
        data=[release(i) for i in range(24,31)]
        data[3]['draft']=True
        data[4]['prerelease']=True
        data[5]['assets']=[]
        data[6]['assets'][0]['digest']=None
        self.assertEqual(plan(data,[PIN]),{})

    def test_separation(self):
        raw=dict(version=PIN,verdict='error',category='lock-pin',elapsed_ms=4,evidence='/private/data')
        cell=dict(original=raw,trial=dict(raw,verdict='pass',category='none'),state='refreshed')
        before=report('a',[PIN],[cell],'original')
        after=report('a',[PIN],[cell],'trial')
        self.assertEqual(before['exit_code'],2)
        self.assertEqual(after['exit_code'],0)
        self.assertNotIn('/private',str(before))
        self.assertEqual(stats([before])['unknowns']['lock-pin'],1)

    def test_recovery_diagnostic_preserves_uncertainty(self):
        raw=dict(version=PIN, verdict='error', category='lock-pin', elapsed_ms=1, evidence='')
        cell=dict(original=raw,trial=raw,state='resolution-failed',resolution='official-package-missing')
        self.assertEqual(report('r',[PIN],[cell],'original')['rows'][0]['category'],'lock-pin')
        trial=report('r',[PIN],[cell],'trial')
        self.assertEqual(trial['rows'][0]['category'],'official-package-missing')
        self.assertEqual(trial['exit_code'],2)
        cell['resolution']='private path'
        self.assertNotIn('private path',str(report('r',[PIN],[cell],'trial')))

    def test_missing_worker(self):
        self.assertEqual(report('a',[PIN],[None],'cold')['exit_code'],2)
        with self.assertRaises(ValueError):
            report('a',[PIN],[],'trial')

    def test_history_and_coverage(self):
        import json
        from report import consolidate
        cohort={str(i):'sha' for i in range(12)}
        raw=dict(version=PIN,verdict='pass',category='none',elapsed_ms=1,evidence='')
        cell=dict(original=raw,cold=raw,trial=raw,state='unchanged')
        with patch('report.SHARDS',4), tempfile.TemporaryDirectory() as d, patch('report.sources',return_value=cohort), patch('report.Path',side_effect=lambda x:Path(d)/x):
            for i in range(4):
                (Path(d)/f'part-{i}.json').write_text(json.dumps({name:[cell] for name in list(cohort)[i::4]}))
            self.assertEqual(len(consolidate([PIN])[0]['original']),12)
            (Path(d)/'part-0.json').write_text(json.dumps({n:[None] for n in list(cohort)[::4]}))
            with self.assertRaises(ValueError):
                consolidate([PIN])

    def test_identity(self):
        with self.assertRaises(ValueError):
            clean(dict(version='wrong'),PIN)


if __name__=='__main__':
    unittest.main()

import unittest
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess
import worker
from scan import plan, PIN, BUILDER
from report import clean, report, stats


def release(number):
    v='0.0.'+str(number)
    return dict(tag_name='v'+v, draft=False, prerelease=False, assets=[
        dict(name='blood-'+v+'-linux-x86_64.tar.gz', digest='sha256:'+BUILDER)])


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


class Scan(unittest.TestCase):
    def test_workflow_shard_preserves_release_checksums(self):
        import json
        import runpy
        import sys
        import scan
        with tempfile.TemporaryDirectory() as tmp:
            versions = plan([release(n) for n in (24,25,26)],[])
            # Exercise the actual Actions entry point up to the first network operation.
            with patch.dict(scan.os.environ,VERSIONS=json.dumps(versions)), patch.object(
                    sys,'argv',['automation/scan.py','0']), patch('tempfile.mkdtemp',return_value=tmp), patch(
                    'subprocess.run',side_effect=InterruptedError('download boundary')) as download:
                with self.assertRaisesRegex(InterruptedError,'download boundary'):
                    runpy.run_path('automation/scan.py',run_name='__main__')
                self.assertIn('v0.0.24',str(download.call_args))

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

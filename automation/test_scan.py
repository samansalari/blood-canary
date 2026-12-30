import unittest
import hashlib
import tempfile
from pathlib import Path
from unittest.mock import patch
from subprocess import CompletedProcess, TimeoutExpired
import worker
from scan import plan, PIN, BUILDER, manifest, mirror_entry, member_entry, unknowns, replay, sources
from report import clean, report, stats, diagnose, compare, archive


def release(number):
    v='0.0.'+str(number)
    return dict(tag_name='v'+v, draft=False, prerelease=False, assets=[
        dict(name='blood-'+v+'-linux-x86_64.tar.gz', digest='sha256:'+BUILDER)])


def row(verdict, category='none'):
    return dict(version=PIN, verdict=verdict, category=category, evidence='', elapsed_ms=1)


class Worker(unittest.TestCase):
    """measure() against a stand-in compiler: every exit leaves a complete, honest cell."""

    def measure(self, checks, run=None, members=()):
        calls = []

        def default(args, cwd, env, timeout=45):
            calls.append(args[1:])
            if args[-1] == 'update':
                (cwd / 'package.lock').write_bytes(b'updated')
            return CompletedProcess(args, 0, 'blood ' + PIN, '')

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'src').mkdir()
            (root / 'src/package.lock').write_bytes(b'original')
            store = root / 'members'
            store.mkdir()
            for name in members:
                (store / name).mkdir(parents=True)
                (store / name / 'package.blood').write_text('Package {}')
            (store / '.restore').write_text('\n'.join(members))
            with patch.object(worker, 'ROOT', root), patch.object(worker, 'MEMBERS', store), \
                    patch.object(worker, 'check', side_effect=checks), patch.object(worker, 'run', side_effect=run or default):
                cell = worker.measure(PIN, {})
            self.assertEqual((root / 'src/package.lock').read_bytes(), b'original')
            self.assertFalse((root / PIN).exists())
        self.assertEqual(cell['before'], hashlib.sha256(b'original').hexdigest())
        return cell, calls

    def test_accepted_checkout_is_left_alone(self):
        cell, calls = self.measure([row('pass')])
        self.assertEqual((cell['state'], cell['after'], cell['failure']), ('unchanged', cell['before'], None))
        self.assertEqual(calls, [['--version']])

    def test_refresh_records_the_lock_it_produced(self):
        cell, calls = self.measure([row('error', 'lock-pin'), row('error', 'lock-pin'), row('pass')])
        self.assertEqual(cell['after'], hashlib.sha256(b'updated').hexdigest())
        self.assertEqual((cell['state'], cell['original']['verdict'], cell['trial']['verdict']), ('refreshed', 'error', 'pass'))
        self.assertEqual([p['phase'] for p in cell['phases']],
                         ['copy', 'identify', 'cold', 'fetch', 'original', 'restore', 'update', 'trial'])

    def test_verdicts_about_the_host_are_never_retried(self):
        for category in worker.FINAL:
            cell, calls = self.measure([row('error', category)])
            self.assertEqual((calls, cell['state'], cell['trial']['category']), ([['--version']], 'unchanged', category))

    def test_a_rejection_is_final(self):
        cell, calls = self.measure([row('fail', 'dot_call')])
        self.assertEqual((calls, cell['trial']['verdict']), ([['--version']], 'fail'))

    def test_stalled_phase_keeps_identity_locks_and_cleanup(self):
        cell, _ = self.measure(TimeoutExpired('check', 1))
        self.assertEqual((cell['failure'], cell['cold'], cell['after']), ('cold', None, cell['before']))
        self.assertEqual(cell['phases'][-1], dict(phase='cold', exit=None, seconds=0.0, detail='timed out'))
        self.assertEqual(cell['compiler'], 'blood ' + PIN)

    def test_fetch_may_not_rewrite_the_shipped_lock(self):
        def run(args, cwd, env, timeout=45):
            if args[-1] == 'fetch':
                (cwd / 'package.lock').write_bytes(b'tampered')
            return CompletedProcess(args, 0, '', '')
        cell, _ = self.measure([row('error', 'offline-cache')], run)
        self.assertEqual((cell['failure'], cell['original']['category'], cell['state']), ('fetch', 'offline-cache', 'unchanged'))

    def test_failed_resolution_keeps_the_original_result(self):
        def run(args, cwd, env, timeout=45):
            return CompletedProcess(args, int(args[-1] in ('fetch', 'update')), '', 'pkg: /job/x/secret no route')
        cell, _ = self.measure([row('error', 'lock-pin')], run)
        self.assertEqual((cell['state'], cell['trial']['category'], cell['failure']), ('resolution-failed', 'lock-pin', None))
        self.assertNotIn('/job', str(cell['phases']))

    def test_reviewed_members_are_restored_before_any_refresh(self):
        cell, calls = self.measure([row('error', 'missing-member'), row('pass')],
                                   lambda args, cwd, env, timeout=45: CompletedProcess(args, 1, '', ''), ['pkg/svg'])
        self.assertEqual((cell['state'], cell['restored'], cell['original']['verdict'], cell['trial']['verdict']),
                         ('restored', ['pkg/svg'], 'error', 'pass'))

    def test_unrestorable_member_stays_unknown_without_a_refresh(self):
        cell, calls = self.measure([row('error', 'missing-member')] * 2,
                                   lambda args, cwd, env, timeout=45: CompletedProcess(args, 1, '', ''))
        self.assertEqual((cell['state'], cell['trial']['category']), ('unchanged', 'missing-member'))
        self.assertNotIn(['pkg', 'update'], calls)

    def test_restore_refuses_links_and_paths_outside_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            store, project = Path(tmp) / 'members', Path(tmp) / 'project'
            (store / 'pkg/a').mkdir(parents=True)
            project.mkdir()
            (store / 'pkg/a/link').symlink_to('/etc/passwd')
            (store / '.restore').write_text('../escape\npkg/a')
            with patch.object(worker, 'MEMBERS', store), self.assertRaises(ValueError):
                worker.restore(project)
            self.assertFalse((Path(tmp) / 'escape').exists())

    def test_lock_changes_keep_only_well_formed_fields(self):
        before = {'a': ['refs/tags/v1', 'a' * 40], 'b': ['', 'b' * 40], 'x y': ['', 'c' * 40]}
        after = {'a': ['refs/tags/v2', 'd' * 40], 'b': ['', 'b' * 40], 'x y': ['', 'e' * 40], 'c': ['$(id)', 'f' * 40]}
        self.assertEqual(worker.lock_changes(before, after),
                         [dict(name='a', ref=['refs/tags/v1', 'refs/tags/v2'], commit=['a' * 40, 'd' * 40])])

    def test_diagnostic_text_has_no_container_paths(self):
        text = worker.tidy('/job/0.0.26/src/a.blood: bad\n  see /tmp/db/x and /tools/0.0.26/blood', Path('/job/0.0.26'))
        self.assertEqual(text, 'src/a.blood: bad see <path> and <path>')
        self.assertEqual(len(worker.tidy('x' * 9000, Path('/job/v'))), worker.DETAIL)


class Manifests(unittest.TestCase):
    def test_reviewed_lists_are_valid_and_name_pinned_projects(self):
        self.assertGreater(len(list(manifest('mirrors.tsv', mirror_entry, 'adonm/vixen'))), 4)
        self.assertEqual(len(list(manifest('members.tsv', member_entry, 'OxFrancesco/blotion'))), 6)

    def test_mirror_entries(self):
        self.assertEqual(mirror_entry('https://knot.example/did:plc:abc', 'a' * 40, '-'), ('knot.example', 'did:plc:abc'))
        for url, sha, ref in [('http://github.com/a/b', 'a' * 40, '-'), ('https://github.com/a/../b', 'a' * 40, '-'),
                              ('https://github.com/a/b', 'main', '-'), ('https://github.com/a/b', 'a' * 40, 'refs/heads/x'),
                              ('https://github.com/a/b?x=1', 'a' * 40, '-'), ('file:///etc', 'a' * 40, '-')]:
            with self.assertRaises(ValueError):
                mirror_entry(url, sha, ref)

    def test_member_entries(self):
        member_entry('pkg/svg', 'https://github.com/a/b', 'a' * 40, 'pkg/svg')
        for member, url in [('../x', 'https://github.com/a/b'), ('/abs', 'https://github.com/a/b'),
                            ('pkg/svg', 'https://example.com/a/b'), ('.git/hooks', 'https://github.com/a/b')]:
            with self.assertRaises(ValueError):
                member_entry(member, url, 'a' * 40, 'pkg/svg')

    def test_replay_selects_published_unknowns_and_refuses_strangers(self):
        names = unknowns()
        self.assertTrue(names and set(names) <= set(sources()))
        with self.assertRaises(ValueError):
            replay('someone/else', [release(n) for n in (24, 25, 26)])


class Scan(unittest.TestCase):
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

    def test_public_diagnostics_have_no_free_text(self):
        step=dict(phase='update',exit=1,seconds=2.26,detail='pkg: /job/secret failed',category=None)
        cell=dict(state='resolution-failed',failure=None,before='a'*64,after='a'*64,changes=[{}],restored=['pkg/svg'],phases=[step])
        public=diagnose(cell)
        self.assertEqual(public['phases'],[dict(phase='update',exit=1,seconds=2.3,category=None)])
        self.assertEqual((public['lock_changes'],public['halted']),(1,None))
        self.assertNotIn('secret',str(public))
        self.assertIsNone(diagnose(None))
        for bad in [dict(cell,before='x'),dict(cell,failure='rm -rf'),dict(cell,restored=['../x']),
                    dict(cell,phases=[dict(step,phase='curl')]),dict(cell,phases=[dict(step,category='A b')])]:
            with self.assertRaises(ValueError):
                diagnose(bad)

    def test_halted_cell_is_unknown_in_every_mode(self):
        cell=dict(cold=None,original=None,trial=None,state='unchanged')
        for mode in ('cold','original','trial'):
            r=report('a',[PIN],[cell],mode)
            self.assertEqual((r['exit_code'],r['rows'][0]['category']),(2,'worker-error'))

    def test_restored_members_are_named_in_the_trial_only(self):
        raw=dict(version=PIN,verdict='error',category='missing-member',elapsed_ms=4,evidence='')
        cell=dict(original=raw,trial=dict(raw,verdict='pass',category='none'),state='restored')
        self.assertEqual(report('a',[PIN],[cell],'original')['rows'][0]['evidence'],'')
        self.assertIn('members restored',report('a',[PIN],[cell],'trial')['rows'][0]['evidence'])

    def test_compare_counts_every_outcome_separately(self):
        def record(name,*cells):
            return dict(project=name,rows=[dict(version=PIN,verdict=v,category=c) for v,c in cells])
        before=[record('a',('error','lock-pin')),record('b',('error','worker-error')),record('c',('error','unclassified')),
                record('d',('pass','none')),record('e',('pass','none')),record('f',('fail','x'))]
        after=[record('a',('pass','none')),record('b',('fail','dot_call')),record('c',('error','timeout')),
               record('d',('error','timeout')),record('e',('pass','none')),record('f',('pass','none'))]
        result=compare(before,after)
        self.assertEqual(result['counts'],{'resolved-pass':1,'resolved-rejection':1,'residual-unknown':1,
                                           'new-unknown':1,'same':1,'changed-verdict':1})
        self.assertEqual(len(result['cells']),5)
        with self.assertRaises(KeyError):
            compare(before,after[1:])

    def test_rerun_keeps_the_replaced_snapshot_under_its_run(self):
        import json
        with tempfile.TemporaryDirectory() as d, patch('report.SITE',Path(d)):
            history=Path(d)/'history'
            history.mkdir()
            self.assertIsNone(archive(PIN))
            (history/f'{PIN}.json').write_text(json.dumps(dict(run='41')))
            (history/f'{PIN}-trial.jsonl').write_text('first')
            self.assertEqual(archive(PIN),'41')
            (history/f'{PIN}-trial.jsonl').write_text('second')
            self.assertEqual(archive(PIN),'41')
            self.assertEqual((history/'runs/41'/f'{PIN}-trial.jsonl').read_text(),'first')

    def test_identity(self):
        with self.assertRaises(ValueError):
            clean(dict(version='wrong'),PIN)


if __name__=='__main__':
    unittest.main()

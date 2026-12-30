import unittest
from scan import plan, PIN, BUILDER
from report import clean, report, stats


def release(number):
    v='0.0.'+str(number)
    return dict(tag_name='v'+v, draft=False, prerelease=False, assets=[
        dict(name='blood-'+v+'-linux-x86_64.tar.gz', digest='sha256:'+BUILDER)])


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
        from unittest.mock import patch
        import tempfile
        import json
        from pathlib import Path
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

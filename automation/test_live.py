import unittest
from unittest.mock import patch
import json
import os
from pathlib import Path
import tempfile

import live


def repository(name):
    return dict(nameWithOwner=name,isArchived=False,isFork=False,isPrivate=False,
                defaultBranchRef={'target':{'oid':'a'*40,'tree':{'entries':[
                    {'name':'package.blood','type':'blob'}]}}})


class Discovery(unittest.TestCase):
    def test_pages_exclusions_and_case_insensitive_dedup(self):
        item = repository('owner/test')
        pages = {
            None: dict(nodes=[item,repository('Owner/Test'),dict(item,isFork=True,nameWithOwner='other/f'),
                              dict(item,isPrivate=True,nameWithOwner='other/p'),
                              dict(item,isArchived=True,nameWithOwner='other/a'),
                              dict(item,defaultBranchRef=None,nameWithOwner='other/empty')],
                       pageInfo={'hasNextPage':True,'endCursor':'second'}),
            'second': dict(nodes=[repository('other/repo')],pageInfo={'hasNextPage':False})}
        with patch.object(live,'LIMIT',2):
            self.assertEqual(live.discover(pages.get,lambda name,sha:True),{'owner/test':'a'*40,'other/repo':'a'*40})

    def test_source_tree_is_checked_before_sampling(self):
        entry = dict(type='blob',path='src/main.blood',size=80,mode='100644')
        def valid(**changes):
            return live.eligible_tree(dict(truncated=False,tree=[dict(entry,**changes)]))
        self.assertTrue(valid())
        self.assertFalse(valid(size=40_000_001))
        self.assertFalse(valid(mode='120000'))
        self.assertFalse(valid(path='package.blood'))
        self.assertFalse(live.eligible_tree(dict(truncated=True,tree=[entry])))

    def test_links_are_idempotent(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder)/f for f in ('index.html','trial.html')]
            for path in paths:
                path.write_text('<a href="latest.json">Statistics</a>')
            for _ in range(2):
                live.link_benchmark(Path(folder))
            for path in paths:
                self.assertEqual(path.read_text().count('href="live/"'),1)

    def test_partial_sample_cannot_publish(self):
        with self.assertRaises(ValueError):
            live.discover(lambda _: dict(nodes=[],pageInfo={'hasNextPage':False}))

    def test_duplicate_trigger_skips_discovery(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(live,'ROOT',Path(folder)), patch.dict(os.environ, GITHUB_EVENT_NAME='workflow_run'):
            run = json.loads(Path('site/latest.json').read_text())['run']
            (live.ROOT/'latest.json').write_text(json.dumps({'benchmark_run':run}))
            with patch.object(live,'discover') as fetch:
                live.prepare()
                fetch.assert_not_called()


if __name__ == '__main__':
    unittest.main()

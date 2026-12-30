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
            self.assertEqual(live.discover(pages.get),{'owner/test':'a'*40,'other/repo':'a'*40})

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

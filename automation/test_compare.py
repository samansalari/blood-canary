import unittest
from compare import compare


class MatchedMeasurements(unittest.TestCase):
    def test_only_identical_triples_contribute(self):
        unknown = dict(verdict="error", category="offline-cache")
        passed = dict(verdict="pass", category="none")
        failed = dict(verdict="fail", category="manifest-schema")
        old = {
            ("a/b", "A", "1"): passed,
            ("a/b", "A", "2"): unknown,
            ("a/b", "A", "3"): passed,
            ("c/d", "X", "2"): unknown,
        }
        new = {
            ("a/b", "A", "2"): failed,
            ("a/b", "A", "3"): unknown,
            ("a/b", "A", "4"): passed,
            ("c/d", "Y", "2"): passed,
        }
        result = compare(old, new)
        self.assertEqual(result["checks"], 2)
        self.assertEqual(result["before"], result["after"])
        self.assertEqual(result["resolved_by_prior_reason"], {"offline-cache": 1})
        self.assertEqual(result["transitions"], {"error->fail": 1, "pass->error": 1})
        self.assertEqual(result["lost"][0]["version"], "3")

    def test_no_overlap_is_not_a_zero_change(self):
        with self.assertRaises(ValueError):
            compare({}, {})

"""Exercise the manual operator entry points without downloading toolchains."""

import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import manual


class LocalManager(unittest.TestCase):
    def test_empty_selection_does_not_prepare_a_worker(self):
        with patch.object(manual.scan, "prepare") as prepare:
            manual.measure({}, {}, 8)
            prepare.assert_not_called()

    def test_local_parts_share_one_temporary_store_and_keep_cohort_order(self):
        cohort = {str(i): str(i) * 40 for i in range(7)}
        versions = {"0.0.27": "a" * 64}
        received = []

        def measure(index, versions, sources, stride, tools, tags, store):
            self.assertTrue(tools.is_dir() and store.is_dir())
            received.append((store, list(sources)[index::stride]))

        with (
            patch.object(manual.scan, "prepare") as prepare,
            patch.object(manual.scan, "releases", return_value={}),
            patch.object(manual.scan, "measure_part", side_effect=measure),
        ):
            manual.measure(cohort, versions, 3)
        prepare.assert_called_once()
        self.assertEqual(len({s for s, _ in received}), 1)
        self.assertFalse(received[0][0].exists())
        self.assertEqual(
            [names for _, names in received], [["0", "3", "6"], ["1", "4"], ["2", "5"]]
        )

    def test_existing_output_is_protected_before_build(self):
        with (
            tempfile.TemporaryDirectory() as output,
            patch("sys.argv", ["manual.py", "dashboard", "--output", output]),
            patch("subprocess.run") as build,
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as exit_status,
        ):
            manual.main()
        self.assertEqual(exit_status.exception.code, 2)
        build.assert_not_called()

    def test_failed_verification_publishes_nothing(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            patch.dict(os.environ),
        ):
            Path("site").mkdir()
            Path("automation").mkdir()
            Path("site/last").write_text("good")
            with (
                patch("sys.argv", ["manual.py", "dashboard", "--output", "out"]),
                patch("subprocess.run"),
                patch.object(
                    manual.live,
                    "redraw",
                    side_effect=lambda: Path("site/last").write_text("bad"),
                ),
                patch.object(
                    manual.verify_live,
                    "verify",
                    side_effect=[None, ValueError("invalid badge")],
                ),
                self.assertRaisesRegex(ValueError, "invalid badge"),
            ):
                manual.main()
            self.assertFalse(Path("out").exists())
            self.assertEqual(Path("site/last").read_text(), "good")

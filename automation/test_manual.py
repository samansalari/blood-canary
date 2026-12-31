"""Exercise the manual operator entry points without downloading toolchains."""

import contextlib
import hashlib
import io
import json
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
            Path("triage").mkdir()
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


def measured(project, *verdicts):
    """A published row whose transitions follow from its verdicts."""
    rows = [
        dict(version=f"0.0.{8 + i}", verdict=v, category="x")
        for i, v in enumerate(verdicts)
    ]
    changes = [manual.report.transition(a, b) for a, b in zip(verdicts, verdicts[1:])]
    return dict(project=project, rows=rows, transitions=changes)


class Triage(unittest.TestCase):
    def published(self):
        """Row files and a report shaped like the Blood program's, written by hand."""
        Path("site/live").mkdir(parents=True)
        Path("site/history").mkdir()
        Path("site/triage").mkdir()
        for folder in (Path("site"), Path("site/live")):
            (folder / "latest.json").write_text('{"versions": ["0.0.8", "0.0.9"]}')
        rows = [
            measured("a/p", "pass", "fail"),
            measured("a/q", "pass", "fail"),
            measured("b/r", "fail", "pass"),
            measured("c/s", "pass", "error"),
        ]
        text = "".join(json.dumps(r) + "\n" for r in rows)
        sections = []
        for name, path in manual.triage_inputs():
            Path(path).write_text(text)
            pair = {"from": "0.0.8", "to": "0.0.9"}
            group = dict(
                pair,
                kind="regression",
                category="x",
                projects=2,
                members=["a/p", "a/q"],
            )
            back = dict(
                pair, kind="recovery", category="x", projects=1, members=["b/r"]
            )
            sections.append(
                dict(
                    name=name,
                    source=path,
                    sha256=hashlib.sha256(text.encode()).hexdigest(),
                    projects=4,
                    pairs=[
                        dict(
                            pair,
                            regression=2,
                            recovered=1,
                            stable=0,
                            still_failing=0,
                            inconclusive=1,
                        )
                    ],
                    groups=[group, back],
                    inconclusive=[
                        dict(pair, before="pass", after="error", category="x", count=1)
                    ],
                )
            )
        Path("site/triage/report.md").write_text("report")
        return sections

    def save(self, sections):
        Path("site/triage/report.json").write_text(json.dumps(dict(sections=sections)))

    def refused(self, sections, message):
        self.save(sections)
        with self.assertRaisesRegex(ValueError, message):
            manual.verify_triage()

    def test_report_must_describe_the_rows_beside_it(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            sections = self.published()
            self.assertEqual(
                [path for _, path in manual.triage_inputs()][2:],
                ["site/history/0.0.9-trial.jsonl", "site/history/0.0.9.jsonl"],
            )
            self.save(sections)
            manual.verify_triage()
            # A member dropped from a group, or an unknown counted as a verdict, is refused.
            sections[0]["groups"][0]["members"] = ["a/p"]
            self.refused(sections, "regression groups disagree")
            sections[0]["groups"][0]["members"] = ["a/p", "c/s"]
            self.refused(sections, "change groups disagree")
            sections[0]["groups"][0]["members"] = ["a/p", "a/q"]
            sections[1]["inconclusive"][0]["after"] = "fail"
            self.refused(sections, "counts an unknown as a verdict")
            sections[1]["inconclusive"][0]["after"] = "error"
            sections[2]["inconclusive"] = []
            self.refused(sections, "inconclusive changes disagree")
            sections[2]["inconclusive"] = sections[1]["inconclusive"]
            # New rows make the report stale until it is regenerated.
            with Path("site/live/trial.jsonl").open("a") as rows:
                rows.write(json.dumps(measured("d/t", "pass", "pass")) + "\n")
            self.refused(sections, "stale")

    def test_transition_recount_uses_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.chdir(tmp):
            section = self.published()[0]
            rows = [
                json.loads(line)
                for line in Path(section["source"]).read_bytes().splitlines()
            ]
            # Leave all transition strings unchanged. Correct totals must reflect the new verdict.
            rows[0]["rows"][1]["verdict"] = "error"
            with self.assertRaisesRegex(ValueError, "pair totals disagree"):
                manual.verify_section(section, rows)

    def test_skipped_release_is_recounted_as_inconclusive(self):
        row = measured("a/p", "pass", "fail")
        row["rows"][1]["version"] = "0.0.10"
        pair = {"from": "0.0.8", "to": "0.0.10"}
        section = dict(
            name="live/trial",
            projects=1,
            groups=[],
            pairs=[
                dict(
                    pair,
                    regression=0,
                    recovered=0,
                    stable=0,
                    still_failing=0,
                    inconclusive=1,
                )
            ],
            inconclusive=[
                dict(
                    pair, before="pass", after="fail", category="release-gap", count=1
                )
            ],
        )
        manual.verify_section(section, [row])
        section["inconclusive"][0]["category"] = "x"
        with self.assertRaisesRegex(ValueError, "counts an unknown as a verdict"):
            manual.verify_section(section, [row])
        for after, expected in (("0.0.10", True), ("0.1.0", True), ("1.0.0", True)):
            self.assertEqual(manual.consecutive("0.0.9", after), expected)
        for after in ("0.0.11", "0.0.9", "0.1.1", "0.0.8"):
            self.assertFalse(manual.consecutive("0.0.9", after))

    def test_triage_command_reads_published_rows_and_runs_no_scan(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            patch.dict(os.environ),
        ):
            self.published()
            Path("automation").mkdir()
            Path("triage").mkdir()
            with (
                patch("sys.argv", ["manual.py", "triage", "--output", "out"]),
                patch("subprocess.run") as run,
                patch.object(manual, "verify_benchmark") as benchmark,
                patch.object(manual.verify_live, "verify") as live,
                patch.object(manual, "verify_triage") as verify,
                patch.object(manual.triage_dashboard, "publish") as render,
                patch.object(manual.triage_dashboard, "verify_manifest") as manifest,
                patch.object(manual, "measure") as measure,
                contextlib.redirect_stdout(io.StringIO()),
            ):
                manual.main()
            commands = [call.args[0] for call in run.call_args_list]
            self.assertEqual(commands[0][1:], ["build", "-o", "../canary-triage"])
            self.assertEqual(run.call_args_list[0].kwargs["cwd"], "triage")
            # The reader itself is run by the dashboard build, which rebuilds the report.
            self.assertEqual(len(commands), 1)
            benchmark.assert_called_once()
            live.assert_called_once_with(manual.live.ROOT)
            verify.assert_called_once()
            render.assert_called_once_with("./canary-triage", Path("site"))
            manifest.assert_called_once_with(Path("site"))
            measure.assert_not_called()
            self.assertTrue(Path("out/latest.json").is_file())

    def test_verify_checks_the_manifest_without_building(self):
        with (
            patch("sys.argv", ["manual.py", "verify"]),
            patch("subprocess.run") as run,
            patch.object(manual, "verify_benchmark"),
            patch.object(manual.verify_live, "verify"),
            patch.object(manual, "verify_triage") as verify,
            patch.object(
                manual.triage_dashboard,
                "verify_manifest",
                side_effect=ValueError("stale"),
            ),
            self.assertRaisesRegex(ValueError, "stale"),
        ):
            manual.main()
        verify.assert_called_once()
        run.assert_not_called()

    def test_invalid_live_pins_stop_before_rendering(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.chdir(tmp),
            patch.dict(os.environ),
        ):
            self.published()
            Path("automation").mkdir()
            Path("triage").mkdir()
            with (
                patch("sys.argv", ["manual.py", "triage", "--output", "out"]),
                patch("subprocess.run"),
                patch.object(manual, "verify_benchmark"),
                patch.object(
                    manual.verify_live, "verify", side_effect=ValueError("bad pins")
                ),
                patch.object(manual, "triage") as render,
                self.assertRaisesRegex(ValueError, "bad pins"),
            ):
                manual.main()
            render.assert_not_called()
            self.assertFalse(Path("out").exists())

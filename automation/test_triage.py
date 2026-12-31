from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import triage


class TriageDashboard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.site = Path(temp.name)
        self.out = self.site / "triage"
        self.out.mkdir()
        (self.out / "report.json").write_text('{"sections":[]}')
        (self.out / "report.md").write_text("Report")
        (self.site / "live").mkdir()
        self.sources = [
            "live/trial.jsonl",
            "live/original.jsonl",
            "history/0.0.27-trial.jsonl",
            "history/0.0.27.jsonl",
        ]
        (self.site / "history").mkdir()
        for source in self.sources:
            (self.site / source).write_text(source)
        versions = ["0.0.26", "0.0.27"]
        meta = dict(
            versions=versions,
            repositories=1,
            date="2026-12-30",
            platform="linux-x86_64",
        )
        for folder in (self.site, self.site / "live"):
            (folder / "latest.json").write_text(json.dumps(meta))
        window = dict(
            before=versions[0],
            after=versions[1],
            pairs=1,
            unknown_pairs=0,
            regressions=1,
        )
        group = dict(
            window,
            category="ownership",
            code="",
            projects=1,
            owners=1,
            label="review",
            reason="a < b & c",
            items=[dict(project="a/b", commit="a" * 40)],
        )
        self.report = dict(
            schema=1,
            versions=versions,
            projects=1,
            regressions=1,
            windows=[window],
            groups=[group],
        )
        self.views = None

    def engine(self, command, **_):
        """Stand in for the reader: one view per row file, then the combined report."""
        if len(command) == 2:
            view = self.views.pop(0) if self.views else self.report
            if isinstance(view, Exception):
                raise view
            return json.dumps(view).encode()
        for name in triage.REPORTS:
            (Path(command[1]) / name).write_text("built " + name)
        return b""

    @patch("triage.subprocess.check_output")
    def test_sources_links_and_read_only_verification(self, run):
        run.side_effect = self.engine
        triage.publish("cli", self.site)
        calls = [c.args[0] for c in run.call_args_list]
        self.assertEqual(calls[:4], [["cli", self.site / s] for s in self.sources])
        self.assertEqual(
            calls[4][2:],
            [
                part
                for name, source in zip(
                    (
                        "live/trial",
                        "live/original",
                        "benchmark/trial",
                        "benchmark/original",
                    ),
                    self.sources,
                )
                for part in (name, str(self.site / source))
            ],
        )
        self.assertEqual(len(calls), 5)
        self.assertEqual((self.out / "report.md").read_text(), "built report.md")
        html = (self.out / "index.html").read_text()
        for source in self.sources:
            self.assertIn(f'href="../{source}"', html)
        self.assertIn('href="https://github.com/a/b/tree/' + "a" * 40 + '"', html)
        self.assertIn("a &lt; b &amp; c", html)
        manifest = (self.out / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(manifest), 13)
        for line in manifest:
            digest, name = line.split("  ")
            self.assertEqual(
                digest, sha256((self.site / name).read_bytes()).hexdigest()
            )
        triage.verify_manifest(self.site)
        triage.publish("cli", self.site, check=True)
        stale = self.out / "benchmark-original.json"
        stale.write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "stale"):
            triage.publish("cli", self.site, check=True)
        self.assertEqual(stale.read_bytes(), b"stale")
        with self.assertRaisesRegex(ValueError, "Stale triage"):
            triage.verify_manifest(self.site)

    @patch("triage.subprocess.check_output")
    def test_combined_reports_and_metadata_are_required_and_checksummed(self, run):
        run.side_effect = self.engine
        triage.publish("cli", self.site)
        for name in ("latest.json", "live/latest.json"):
            with self.subTest(name=name):
                path = self.site / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "Stale triage"):
                    triage.verify_manifest(self.site)
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    triage.publish("cli", self.site, check=True)
                path.write_bytes(original)

    @patch("triage.subprocess.check_output")
    def test_edited_combined_report_is_refused_even_with_a_matching_manifest(self, run):
        run.side_effect = self.engine
        triage.publish("cli", self.site)
        sums = self.out / "SHA256SUMS"
        for name in triage.REPORTS:
            with self.subTest(name=name):
                path, manifest = self.out / name, sums.read_bytes()
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "Stale triage"):
                    triage.verify_manifest(self.site)
                # Updating the checksum line by hand satisfies the manifest and nothing else.
                sums.write_bytes(
                    manifest.replace(
                        sha256(original).hexdigest().encode(),
                        sha256(path.read_bytes()).hexdigest().encode(),
                    )
                )
                triage.verify_manifest(self.site)
                with self.assertRaisesRegex(ValueError, "stale triage output"):
                    triage.publish("cli", self.site, check=True)
                path.unlink()
                with self.assertRaisesRegex(ValueError, "Missing or stale"):
                    triage.publish("cli", self.site, check=True)
                path.write_bytes(original)
                sums.write_bytes(manifest)
                triage.publish("cli", self.site, check=True)

    @patch("triage.subprocess.check_output")
    def test_extra_paths_in_manifest_are_rejected_without_opening_them(self, run):
        run.side_effect = self.engine
        triage.publish("cli", self.site)
        with (self.out / "SHA256SUMS").open("a") as file:
            file.write("0" * 64 + "  ../absent\n")
        with self.assertRaisesRegex(ValueError, "Stale triage"):
            triage.verify_manifest(self.site)

    def test_representative_can_differ_from_first_project(self):
        group = self.report["groups"][0]
        group.update(representative="z/prj", label="compiler-candidate")
        group["items"].append(dict(project="z/prj", commit="c" * 40))
        html = triage.group_html(group)
        self.assertIn('href="https://github.com/z/prj/tree/' + "c" * 40 + '"', html)
        self.assertIn('class="compiler-candidate"', html)

    @patch("triage.subprocess.check_output")
    def test_newer_benchmark_does_not_change_live_window(self, run):
        path = self.site / "latest.json"
        meta = json.loads(path.read_bytes())
        meta["versions"] = ["0.0.27", "0.0.28"]
        path.write_text(json.dumps(meta))
        for source in self.sources[2:]:
            (self.site / source.replace("27", "28")).touch()
        newer = dict(self.report, versions=meta["versions"])
        self.views = [self.report, self.report, newer, newer]
        run.side_effect = self.engine
        triage.publish("cli", self.site)
        self.assertIn(
            "history/0.0.28-trial.jsonl", (self.out / "index.html").read_text()
        )

    @patch("triage.subprocess.check_output")
    def test_failed_last_report_publishes_nothing(self, run):
        self.views = [self.report] * 3 + [subprocess.CalledProcessError(1, "cli")]
        run.side_effect = self.engine
        with self.assertRaises(subprocess.CalledProcessError):
            triage.publish("cli", self.site)
        self.assertEqual(
            {f.name for f in self.out.iterdir()}, {"report.json", "report.md"}
        )

    @patch("triage.subprocess.check_output")
    def test_incomplete_snapshot_rejected(self, run):
        self.views = [dict(self.report, projects=0)]
        run.side_effect = self.engine
        with self.assertRaisesRegex(ValueError, "Snapshot mismatch"):
            triage.publish("cli", self.site)
        self.assertEqual(
            {f.name for f in self.out.iterdir()}, {"report.json", "report.md"}
        )

    @patch("triage.subprocess.check_output")
    def test_no_regressions_is_a_valid_report(self, run):
        self.report["windows"][0].update(unknown_pairs=1, regressions=0)
        self.views = [dict(self.report, groups=[], regressions=0)] * 4
        run.side_effect = self.engine
        html = triage.build("cli", self.site)["index.html"].decode()
        self.assertEqual(html.count("No pass-to-rejection transitions."), 4)


class Navigation(unittest.TestCase):
    def test_every_dashboard_links_to_its_own_section_once(self):
        with tempfile.TemporaryDirectory() as temp:
            site = Path(temp)
            (site / "live").mkdir()
            for page in ("index.html", "trial.html"):
                (site / page).write_text('<a href="latest.json">Statistics</a>')
                (site / "live" / page).write_text(
                    '<a href="../index.html">Pinned benchmark ↗</a>'
                )
            triage.link_dashboards(site)
            triage.link_dashboards(site)
            for mode, page in (("original", "index.html"), ("trial", "trial.html")):
                self.assertEqual(
                    (site / page)
                    .read_text()
                    .count(f"triage/index.html#benchmark-{mode}"),
                    1,
                )
                self.assertEqual(
                    (site / "live" / page)
                    .read_text()
                    .count(f"../triage/index.html#live-{mode}"),
                    1,
                )

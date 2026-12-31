"""Run from the repository root with python3 tests/triage.py /path/to/canary-triage."""

from collections import Counter, defaultdict
from itertools import product
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


def evidence(row):
    note = row["evidence"].removeprefix("Pinned workspace inputs staged. ")
    code = note.removeprefix("Lock regenerated for this compiler. ")
    return code != note, code if re.fullmatch("[a-z_]{1,64}", code) else ""


def ranked(members):
    groups = []
    for (before, after, category, code), events in members.items():
        items = [item for item, _, _ in events]
        owners = {item["project"].split("/")[0].lower() for item in items}
        _, cost, name = min(priority for _, _, priority in events)
        groups.append(
            dict(
                before=before,
                after=after,
                category=category,
                code=code,
                projects=len(items),
                owners=len(owners),
                refreshed=sum(refreshed for _, refreshed, _ in events),
                representative=name,
                cost_ms=cost,
                items=sorted(items, key=lambda item: item["project"]),
            )
        )
    return sorted(
        groups,
        key=lambda g: (-g["projects"], -g["owners"], g["before"], g["after"], g["category"], g["code"]),
    )


def consecutive(before, after):
    major, minor, patch = (int(part) for part in before.split("."))
    return [int(part) for part in after.split(".")] in (
        [major, minor, patch + 1], [major, minor + 1, 0], [major + 1, 0, 0]
    )


def expected(records):
    """Recalculate every event directly from verdicts, ignoring cached transitions."""
    regressions, recoveries, unknowns = defaultdict(list), defaultdict(list), Counter()
    versions = [c["version"] for c in records[0]["rows"]]
    windows = [
        dict(
            before=a,
            after=b,
            pairs=len(records),
            unknown_pairs=0,
            regressions=0,
            recoveries=0,
            stable=0,
            still_failing=0,
        )
        for a, b in zip(versions, versions[1:])
    ]
    for record in records:
        rows = record["rows"]
        for window, left, right in zip(windows, rows, rows[1:]):
            a, b = left["verdict"], right["verdict"]
            pair = left["version"], right["version"]
            if not consecutive(*pair):
                window["unknown_pairs"] += 1
                unknowns[*pair, a, b, "release-gap"] += 1
            elif "error" in (a, b):
                window["unknown_pairs"] += 1
                category = (right if b == "error" else left)["category"]
                unknowns[*pair, a, b, category] += 1
            elif a == b:
                window["stable" if a == "pass" else "still_failing"] += 1
            else:
                window["regressions" if a == "pass" else "recoveries"] += 1
                passed, failed = (left, right) if a == "pass" else (right, left)
                key = *pair, failed["category"], evidence(failed)[1]
                item = dict(project=record["project"], commit=record["commit"])
                refreshed = evidence(right)[0]
                priority = (refreshed or evidence(left)[0], passed["elapsed_ms"], record["project"])
                members = regressions if a == "pass" else recoveries
                members[key].append((item, refreshed, priority))

    return dict(
        schema=1,
        projects=len(records),
        pairs=sum(w["pairs"] for w in windows),
        unknown_pairs=sum(w["unknown_pairs"] for w in windows),
        regressions=sum(w["regressions"] for w in windows),
        versions=versions,
        windows=windows,
        groups=ranked(regressions),
        recoveries=ranked(recoveries),
        inconclusive=[
            {"from": start, "to": end, "before": a, "after": b, "category": category, "count": n}
            for (start, end, a, b, category), n in sorted(unknowns.items())
        ],
    )


def fixture(
    project="owner/project", verdicts=("pass", "fail", "pass"), versions=("0.0.9", "0.0.10", "0.0.11")
):
    rows = []
    for version, verdict in zip(versions, verdicts):
        category = {"pass": "none", "fail": "ownership", "error": "timeout"}[verdict]
        rows.append(
            dict(
                compiler="blood-" + version,
                version=version,
                verdict=verdict,
                category=category,
                evidence="view_escapes" if verdict == "fail" else "",
                elapsed_ms=1,
            )
        )
    return dict(
        schema=1,
        project=project,
        commit="a" * 40,
        rows=rows,
        transitions=["stable", "stable"],  # deliberately stale
        exit_code=2 if "error" in verdicts else int("fail" in verdicts),
    )


class Triage(unittest.TestCase):
    def invoke(self, data):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reports with spaces.jsonl"
            path.write_bytes(data)
            return subprocess.run([BINARY, path], capture_output=True, timeout=90)

    def check_records(self, lines):
        want = expected([json.loads(line) for line in lines])
        output = None
        for order in (lines, reversed(lines)):
            result = self.invoke(b"\n".join(order) + b"\n")
            self.assertEqual(result.returncode, 0, result.stderr[:500])
            if output is not None:
                self.assertEqual(result.stdout, output, "Input order changed triage output")
            output = result.stdout
        actual = json.loads(output)
        for group in actual["groups"] + actual["recoveries"]:
            for key in ("label", "reason"):
                self.assertTrue(group.pop(key).strip())
        self.assertEqual(actual, want)

    def test_published_reports(self):
        release = json.loads(Path("site/latest.json").read_text())["versions"][-1]
        for name in ("live/original", "live/trial", f"history/{release}", f"history/{release}-trial"):
            with self.subTest(report=name):
                self.check_records(Path("site", name + ".jsonl").read_bytes().splitlines())

    def test_all_verdict_triples_and_case_insensitive_owners(self):
        records = [
            fixture(f"owner/p{i}", triple)
            for i, triple in enumerate(product(("pass", "fail", "error"), repeat=3))
        ]
        records.append(fixture("OWNER/another"))
        self.check_records([json.dumps(record).encode() for record in records])

    def test_owner_count_breaks_project_count_ties(self):
        rows = [fixture(name) for name in ("a/one", "A/two", "b/one", "c/two")]
        for record, code in zip(rows, ("borrow", "borrow", "view_escapes", "view_escapes")):
            record["rows"][1]["evidence"] = code
        self.check_records([json.dumps(record).encode() for record in rows])

    def test_prefer_unmodified_locks_then_cost_then_name(self):
        records = [fixture(f"a/{letter}") for letter in "abcde"]
        marker = "Pinned workspace inputs staged. Lock regenerated for this compiler. "
        records[0]["rows"][0]["evidence"] = marker
        records[1]["rows"][1]["evidence"] = marker + "view_escapes"
        for record, elapsed in zip(records, (1, 2, 4, 3, 3)):
            record["rows"][0]["elapsed_ms"] = elapsed
        self.check_records([json.dumps(record).encode() for record in records])

    def test_recovery_uses_passing_cost_and_right_hand_refresh(self):
        rows = [fixture(f"a/{name}", ("fail", "pass", "fail")) for name in "abc"]
        rows[0]["rows"][1]["evidence"] = "Lock regenerated for this compiler. "
        for record, elapsed in zip(rows, (1, 5, 3)):
            record["rows"][1]["elapsed_ms"] = elapsed
        self.check_records([json.dumps(record).encode() for record in rows])

    def test_unknown_on_both_sides_uses_right_reason(self):
        record = fixture(verdicts=("error", "error", "pass"))
        record["rows"][1]["category"] = "member-unavailable"
        self.check_records([json.dumps(record).encode()])

    def test_two_distinct_regressions_at_the_same_pin(self):
        record = fixture(
            verdicts=("pass", "fail", "pass", "fail"), versions=("0.0.25", "0.0.26", "0.0.27", "0.0.28")
        )
        record["rows"][1]["evidence"] = "error in /home/me/private.blood"
        self.check_records([json.dumps(record).encode()])

    def test_skipped_release_compares_nothing(self):
        records = [
            fixture(f"a/{name}", verdicts, ("0.0.9", "0.0.11", "0.0.12"))
            for name, verdicts in (("down", ("pass", "fail", "pass")), ("up", ("fail", "pass", "fail")))
        ]
        lines = [json.dumps(record).encode() for record in records]
        self.check_records(lines)
        actual = json.loads(self.invoke(b"\n".join(lines) + b"\n").stdout)
        self.assertEqual((actual["regressions"], len(actual["groups"]), len(actual["recoveries"])), (1, 1, 1))
        self.assertEqual(actual["windows"][0]["unknown_pairs"], 2)
        self.assertEqual({u["category"] for u in actual["inconclusive"]}, {"release-gap"})

    def test_combined_report_is_not_overwritten_by_bad_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rows.jsonl"
            path.write_text(json.dumps(fixture()) + "\n")
            command = [BINARY, tmp, "live/trial", path]
            subprocess.run(command, check=True, capture_output=True, timeout=10)
            outputs = [Path(tmp) / f"report.{suffix}" for suffix in ("md", "json")]
            before = [p.read_bytes() for p in outputs]
            group = json.loads(before[1])["sections"][0]["groups"][0]
            self.assertEqual(group["members"], ["owner/project"])
            self.assertEqual(group["commit"], "a" * 40)
            for extra in (["live/trial", path], ["other", path.with_suffix(".absent")], ["other"]):
                failure = subprocess.run(command + extra, capture_output=True, timeout=10)
                self.assertEqual(failure.returncode, 2)
                self.assertEqual(failure.stdout, b"")
                self.assertEqual([p.read_bytes() for p in outputs], before)

    def test_bad_input_is_rejected_without_partial_output(self):
        missing = fixture()
        del missing["commit"]
        wrong_verdict = fixture()
        wrong_verdict["rows"][1]["verdict"] = "rejected"
        compiler = fixture()
        compiler["rows"][1]["compiler"] = "blood-0.0.9"
        valid = fixture()
        cases = {
            "missing commit": [missing],
            "short commit": [dict(valid, commit="1" * 39)],
            "nonhex commit": [dict(valid, commit="g" * 40)],
            "null commit": [dict(valid, commit="0" * 40)],
            "noncanonical commit": [dict(valid, commit="A" * 40)],
            "unknown schema": [dict(valid, schema=2)],
            "duplicate": [valid, fixture("Owner/Project")],
            "mixed windows": [valid, fixture("o/b", versions=("0.0.10", "0.0.11", "0.0.12"))],
            "repeated release": [fixture(versions=("0.0.9", "0.0.10", "0.0.10"))],
            "compiler mismatch": [compiler],
            "malformed project": [fixture("org/../test")],
            "descending": [fixture(versions=("0.0.11", "0.0.10", "0.0.9"))],
            "bad verdict": [wrong_verdict],
        }
        for category in ("timeout", "mirror-missing", "worker-error", "invalid-output", "-", "none"):
            record = fixture()
            record["rows"][1]["category"] = category
            cases["contradictory failure " + category] = [record]
        invalid = {name: b"\n".join(json.dumps(r).encode() for r in rows) for name, rows in cases.items()}
        invalid.update(
            empty=b"",
            utf8=b"\xff",
            malformed=json.dumps(valid).encode() + b"\n{",
            oversized=b" " * (1024 * 1024 + 1) + b"\n" + json.dumps(valid).encode(),
        )
        for name, data in invalid.items():
            with self.subTest(case=name):
                result = self.invoke(data)
                self.assertEqual(result.returncode, 2, result.stderr[:500])
                self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    BINARY = Path(sys.argv.pop()).resolve(strict=True)
    unittest.main()

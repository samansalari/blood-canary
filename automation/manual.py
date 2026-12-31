"""One explicit local run. No schedule, publishing credentials, commits or pushes."""

import argparse
from collections import Counter, defaultdict
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import live
import report
import scan
import triage as triage_dashboard
import verify_live


def releases():
    pages = json.loads(
        subprocess.check_output(
            [
                "gh",
                "api",
                "--paginate",
                "--slurp",
                "repos/anomalyco/blood/releases?per_page=100",
            ],
            timeout=90,
        )
    )
    return [release for page in pages for release in page]


def benchmark_plan(force):
    seen = {p.stem for p in Path("site/history").glob("*.jsonl")}
    return scan.plan(releases(), seen, force)


def measure(cohort, versions, stride):
    """Use a single toolchain set and isolated mirror store across all local parts."""
    if not cohort:
        return
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        tools, store = root / "tools", root / "store"
        tools.mkdir()
        store.mkdir()
        scan.prepare(tools, versions)
        tags = scan.releases()
        for index in range(min(stride, len(cohort))):
            scan.measure_part(index, versions, cohort, stride, tools, tags, store)


def replay(name, versions):
    sha = scan.sources().get(name) or live.load(live.ROOT / "latest.json")[
        "commits"
    ].get(name)
    if not sha:
        raise ValueError("Project absent from both published cohorts")
    measure({name: sha}, versions, 1)
    cells = live.load(Path("part-0.json"))[name]
    if not all(cells):
        raise ValueError("Worker did not complete the comparison")
    result = {
        mode: report.report(name, list(versions), cells, mode) for mode in report.MODES
    }
    result.update(commit=sha, platform="linux-x86_64")
    result["locks"] = [
        {k: cell[k] for k in ("state", "before", "after")} for cell in cells
    ]
    result["inputs"] = report.provenance({name: cells}).get(name)
    print(json.dumps(result, indent=2))


def verify_benchmark():
    """Check measured SHAs and per-mode counts against the fixed benchmark."""
    meta = live.load(Path("site/latest.json"))
    versions, sources = meta["versions"], scan.sources()
    require = verify_live.require
    require(
        len(versions) == 3
        and meta["repositories"] == len(sources)
        and meta["checks"] == 3 * len(sources),
        "wrong benchmark size",
    )
    base = Path("site/history")
    require(
        meta == live.load(base / (versions[-1] + ".json")),
        "benchmark metadata mismatch",
    )
    locks = live.load(Path("site") / meta["locks"])
    require(
        locks.keys() == sources.keys() and all(len(row) == 3 for row in locks.values()),
        "wrong lock cohort",
    )
    for mode in report.MODES:
        suffix = "" if mode == "original" else "-" + mode
        file = base / (versions[-1] + suffix + ".jsonl")
        rows = [json.loads(line) for line in file.read_text().splitlines()]
        require(
            len(rows) == len(sources)
            and {r["project"]: r["commit"] for r in rows} == sources,
            f"{mode} benchmark source mismatch",
        )
        require(
            all([c["version"] for c in row["rows"]] == versions for row in rows),
            f"{mode} benchmark version mismatch",
        )
        require(
            report.stats(rows) == meta["metrics"][mode],
            f"{mode} benchmark totals mismatch",
        )
    print(f"Verified {len(sources)} pinned projects across {len(versions)} compilers")


def triage_inputs():
    """The published row files the triage report is built from, benchmark and live."""
    return [
        (key.replace("-", "/"), str(Path("site") / source))
        for key, _, source, _ in triage_dashboard.inputs(Path("site"))
    ]


def triage():
    """Group changes and render the dashboard without running any project checks."""
    triage_dashboard.publish("./canary-triage", Path("site"))
    verify_triage()
    triage_dashboard.verify_manifest(Path("site"))


def consecutive(before, after):
    """The reader's rule: the next patch, or the first release of the next minor or major."""
    major, minor, patch = (int(part) for part in before.split("."))
    return [int(part) for part in after.split(".")] in (
        [major, minor, patch + 1],
        [major, minor + 1, 0],
        [major + 1, 0, 0],
    )


def verify_section(section, rows):
    """Check pair totals and membership against votes, independent of stored transition labels."""
    name = section["name"]
    require = verify_live.require
    require(section["projects"] == len(rows), f"{name} project count disagrees")
    pairs, changes, unknown = defaultdict(Counter), Counter(), Counter()
    for row in rows:
        cells = row["rows"]
        for a, b in zip(cells, cells[1:]):
            pair = a["version"], b["version"]
            before, after = a["verdict"], b["verdict"]
            # Nothing is compared across a skipped release.
            gap = not consecutive(*pair)
            kind = "inconclusive" if gap else report.transition(before, after)
            pairs[pair][kind.replace("-", "_")] += 1
            if kind == "inconclusive":
                reason = b if after == "error" else a
                unknown[
                    pair, before, after, "release-gap" if gap else reason["category"]
                ] += 1
            elif kind in ("regression", "recovered"):
                failed = b if after == "fail" else a
                changes[pair, kind, failed["category"], row["project"]] += 1

    columns = ("regression", "recovered", "stable", "still_failing", "inconclusive")
    reported = {
        (p["from"], p["to"]): {k: p[k] for k in columns} for p in section["pairs"]
    }
    expected = {pair: {k: counts[k] for k in columns} for pair, counts in pairs.items()}
    require(
        reported == expected and len(reported) == len(section["pairs"]),
        f"{name} pair totals disagree with the measured rows",
    )

    actual = Counter()
    for group in section["groups"]:
        kind = group["kind"]
        require(
            kind in ("regression", "recovery")
            and group["projects"] == len(group["members"]),
            f"{name} {kind} groups disagree with member counts",
        )
        column = "recovered" if kind == "recovery" else "regression"
        pair = group["from"], group["to"]
        for project in group["members"]:
            actual[pair, column, group["category"], project] += 1
    require(actual == changes, f"{name} change groups disagree with the measured rows")

    blocked = Counter()
    for item in section["inconclusive"]:
        before, after = item["before"], item["after"]
        pair = item["from"], item["to"]
        require(
            "error" in (before, after)
            or (item["category"] == "release-gap" and not consecutive(*pair)),
            f"{name} counts an unknown as a verdict",
        )
        blocked[pair, before, after, item["category"]] += item["count"]
    require(
        blocked == unknown,
        f"{name} inconclusive changes disagree with the measured rows",
    )


def verify_triage():
    """The report must describe the rows beside it, and its totals must match a recount."""
    require = verify_live.require
    stale = (
        "triage report is stale: run python3 automation/manual.py triage --output DIR"
    )
    sections = live.load(Path("site/triage/report.json"))["sections"]
    require(Path("site/triage/report.md").is_file(), stale)
    inputs = triage_inputs()
    require(len(sections) == len(inputs), stale)
    for section, (name, path) in zip(sections, inputs):
        data = Path(path).read_bytes()
        require(
            (section["name"], section["source"], section["sha256"])
            == (name, path, hashlib.sha256(data).hexdigest()),
            stale,
        )
        verify_section(section, [json.loads(line) for line in data.splitlines()])
    print(f"Verified triage of {len(sections)} row files")


def run(args):
    if args.command == "plan":
        print(json.dumps(benchmark_plan(False), indent=2))
        return
    if args.command == "verify":
        verify_benchmark()
        verify_live.verify(live.ROOT)
        verify_triage()
        triage_dashboard.verify_manifest(Path("site"))
        return
    os.environ["DOCKER_DEFAULT_PLATFORM"] = "linux/amd64"
    os.environ["CANARY_RUN_ID"] = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    if args.command == "triage":
        verify_benchmark()
        verify_live.verify(live.ROOT)
    elif args.command == "dashboard":
        verify_live.verify(live.ROOT, check_badges=False)
        live.redraw()
        verify_live.verify(live.ROOT)
    elif args.command == "benchmark":
        versions = benchmark_plan(args.force)
        if not versions:
            print("No new release")
            return
        os.environ["VERSIONS"] = json.dumps(versions)
        measure(scan.sources(), versions, scan.SHARDS)
        report.main()
        verify_benchmark()
    elif args.command == "project":
        replay(args.name, live.toolchains(live.load(Path("site/latest.json"))))
        return
    elif args.command == "live":
        os.environ["DRAIN_LIVE"] = str(args.drain).lower()
        os.environ["RESUME_LIVE"] = str(args.resume).lower()
        os.environ["REPLAY_LIVE"] = str(args.replay).lower()
        os.environ["REFRESH_MANIFESTS"] = str(args.refresh_manifests).lower()
        if not live.prepare(full_replay=args.full_replay):
            print("No outstanding work")
            return
        plan = live.load(live.PLAN)
        measure(plan["pending"], plan["versions"], live.SHARDS)
        live.render()
        verify_live.verify(live.ROOT)
    # Every snapshot carries a triage of exactly the rows it publishes.
    triage()
    output = Path(args.output)
    if output.exists():
        raise FileExistsError(output)
    shutil.copytree("site", output)
    print(f"Local snapshot written to {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    commands.add_parser("verify")
    commands.add_parser("project").add_argument("name")
    pinned = commands.add_parser("benchmark")
    pinned.add_argument("--force", action="store_true")
    rolling = commands.add_parser("live")
    mode = rolling.add_mutually_exclusive_group()
    for flag in ("resume", "replay", "full-replay", "refresh-manifests", "drain"):
        mode.add_argument("--" + flag, action="store_true")
    for target in (pinned, rolling, *map(commands.add_parser, ("dashboard", "triage"))):
        target.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.command in ("plan", "verify"):
        return run(args)
    if hasattr(args, "output"):
        args.output = args.output.resolve()
        if args.output.exists():
            parser.error("output must be a new directory")
    # Keep raw parts, temporary locks and partially rendered pages out of the checkout.
    binary = os.environ.get("BLOOD_BIN", "blood")
    if "/" in binary:
        binary = str(Path(binary).resolve())
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for file in Path(".").glob("*.blood"):
            shutil.copyfile(file, root / file.name)
        for directory in ("site", "automation", "triage"):
            shutil.copytree(directory, root / directory)
        with contextlib.chdir(root):
            if args.command != "triage":
                subprocess.run([binary, "build", "-o", "canary"], check=True)
            if args.command != "project":
                subprocess.run(
                    [binary, "build", "-o", "../canary-triage"],
                    cwd="triage",
                    check=True,
                )
            run(args)


if __name__ == "__main__":
    main()

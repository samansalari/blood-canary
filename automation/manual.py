"""One explicit local run. No schedule, publishing credentials, commits or pushes."""

import argparse
import contextlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

import live
import report
import scan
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


def run(args):
    if args.command == "plan":
        print(json.dumps(benchmark_plan(False), indent=2))
        return
    if args.command == "verify":
        verify_benchmark()
        verify_live.verify(live.ROOT)
        return
    os.environ["DOCKER_DEFAULT_PLATFORM"] = "linux/amd64"
    os.environ["CANARY_RUN_ID"] = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
    if args.command == "dashboard":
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
    else:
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
    for target in (pinned, rolling, commands.add_parser("dashboard")):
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
        for directory in ("site", "automation"):
            shutil.copytree(directory, root / directory)
        with contextlib.chdir(root):
            subprocess.run([binary, "build", "-o", "canary"], check=True)
            run(args)


if __name__ == "__main__":
    main()

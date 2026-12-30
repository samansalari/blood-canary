"""Compare two published snapshots on identical project, commit and compiler triples."""

from collections import Counter
import json
from pathlib import Path
import argparse


def read(root, live, mode):
    folder = root / "live" if live else root
    meta = json.loads((folder / "latest.json").read_text())
    if live:
        path = meta["data"] if mode == "original" else meta["trial"]["data"]
    else:
        version = meta["versions"][-1]
        suffix = "" if mode == "original" else "-trial"
        path = f"history/{version}{suffix}.jsonl"
    records = {}
    for line in (folder / path).read_text().splitlines():
        row = json.loads(line)
        if [r["version"] for r in row["rows"]] != meta["versions"]:
            raise ValueError("Wrong compiler order")
        for cell in row["rows"]:
            key = row["project"], row["commit"], cell["version"]
            if key in records or cell["verdict"] not in ("pass", "fail", "error"):
                raise ValueError("Invalid or duplicate measurement")
            records[key] = cell
    if len(records) != meta["checks"]:
        raise ValueError("Incomplete matrix")
    return meta, records


def compare(before, after):
    shared = sorted(before.keys() & after.keys())
    if not shared:
        raise ValueError("No shared measurements")
    transitions, resolved, lost = Counter(), Counter(), []
    for key in shared:
        a, b = before[key], after[key]
        source, target = a["verdict"], b["verdict"]
        transitions[f"{source}->{target}"] += 1
        if source == "error" and target != "error":
            resolved[a["category"]] += 1
        if source != "error" and target == "error":
            lost.append(
                dict(
                    project=key[0],
                    commit=key[1],
                    version=key[2],
                    was=source,
                    reason=b["category"],
                )
            )
    old = sum(before[k]["verdict"] == "error" for k in shared)
    new = sum(after[k]["verdict"] == "error" for k in shared)
    return dict(
        checks=len(shared),
        before=old,
        after=new,
        transitions=transitions,
        resolved_by_prior_reason=resolved,
        lost=lost,
    )


def summary(baseline, snapshot, live, mode):
    first, before = read(baseline, live, mode)
    last, after = read(snapshot, live, mode)
    if first["platform"] != last["platform"]:
        raise ValueError("Different platforms")
    if {k[:2] for k in before} != {k[:2] for k in after}:
        raise ValueError("Different source revisions")
    versions = [v for v in last["versions"] if v in first["versions"]]
    for version in versions:
        if live and first["toolchains"][version] != last["toolchains"][version]:
            raise ValueError(f"Compiler digest changed for {version}")
    by_version = {
        v: compare({k: c for k, c in before.items() if k[2] == v}, after)
        for v in versions
    }
    return dict(
        previous_run=first["run"],
        run=last["run"],
        shared=compare(before, after),
        by_version=by_version,
        previous_window=Counter(c["verdict"] for c in before.values()),
        current_window=Counter(c["verdict"] for c in after.values()),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            {
                name: {
                    mode: summary(args.baseline, args.snapshot, live, mode)
                    for mode in ("original", "trial")
                }
                for name, live in (("benchmark", False), ("live", True))
            },
            indent=2,
        )
    )

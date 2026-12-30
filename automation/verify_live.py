"""Cross-check the published files independently of the in-memory plan before deploying."""

from collections import Counter
import json
from pathlib import Path
import re

import report

CARD = re.compile(
    r"<a href='https://github.com/([\w.-]+/[\w.-]+)/tree/([a-f0-9]{40})'>\1</a></b>"
    r"<small>(Checked|Reused|Waiting)</small>"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify(root):
    meta = json.loads((root / "latest.json").read_text())
    index = json.loads((root / "index.json").read_text())
    coverage, commits = meta["coverage"], meta["commits"]
    projects = index["projects"]
    require(
        len(projects) == coverage["indexed"] == len({p["id"] for p in projects.values()}),
        "duplicate or missing repository ID",
    )
    require(
        len(projects) + sum(index["skipped"].values()) == index["candidates"],
        "discovery totals do not reconcile",
    )
    require(
        len(commits)
        == coverage["published"]
        == coverage["checked"] + coverage["reused"]
        == meta["repositories"],
        "coverage totals do not reconcile",
    )
    require(len(commits) * len(meta["versions"]) == meta["checks"], "wrong matrix size")
    require(set(commits) <= projects.keys(), "report outside the discovered index")
    require(len(index.get("deferred", {})) == meta["inspection_pending"], "wrong inspection count")
    backlog = set(meta["backlog"])
    delayed = backlog | set(index.get("deferred", {}))
    delayed.update(n for n, p in projects.items() if commits.get(n) != p["sha"])
    require(
        len(projects.keys() - commits.keys()) == coverage["waiting"].get("first-check-queued", 0),
        "unreported project missing from queue",
    )
    for mode, filename in (("original", "index.html"), ("trial", "trial.html")):
        rows = [json.loads(line) for line in (root / (mode + ".jsonl")).read_text().splitlines()]
        require(
            len(rows) == len(commits) and {row["project"]: row["commit"] for row in rows} == commits,
            f"{mode} measured commits disagree",
        )
        require(
            all([cell["version"] for cell in row["rows"]] == meta["versions"] for row in rows),
            f"{mode} compiler order disagrees",
        )
        require(
            report.stats(rows) == (meta if mode == "original" else meta["trial"])["metrics"],
            f"{mode} metrics disagree",
        )
        cards = CARD.findall((root / filename).read_text())
        require(
            len(cards) == len(commits) and {n: sha for n, sha, _ in cards} == commits,
            f"{mode} missing, duplicate or incorrect project link",
        )
        require(
            {n for n, _, label in cards if label == "Waiting"} == delayed & commits.keys(),
            f"{mode} stale card label",
        )
        labels = Counter(label for _, _, label in cards)
        require(
            labels["Checked"] <= coverage["checked"] and labels["Reused"] <= coverage["reused"],
            f"{mode} inconsistent provenance",
        )
    print(f"Verified {len(commits)} project pairs and {2 * meta['checks']} compiler verdicts")


if __name__ == "__main__":
    verify(Path("site/live"))

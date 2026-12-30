"""Cross-check the published files independently of the in-memory plan before deploying."""

from collections import Counter
import json
from pathlib import Path
import re
from xml.etree import ElementTree

import report

CARD = re.compile(
    r"<a href='https://github.com/([\w.-]+/[\w.-]+)/tree/([a-f0-9]{40})'>\1</a></b>"
    r"<small>(Checked|Reused|Waiting)</small>"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_badges(root, mode, rows):
    folder = root / "badge" / mode
    expected = {r["project"] + ".svg" for r in rows}
    paths = {p.relative_to(folder).as_posix() for p in folder.rglob("*.svg")}
    require(paths == expected, f"{mode} stale or missing badge files")
    words = {"pass": "pass", "fail": "rejected", "error": "unknown"}
    for r in rows:
        cell = r["rows"][-1]
        path = folder / (r["project"] + ".svg")
        svg = ElementTree.parse(path).getroot()
        note = " upgrade trial" if mode == "trial" else ""
        label = f"Blood {cell['version']}{note}: {words[cell['verdict']]}"
        require(
            svg.get("aria-label") == label and svg.findtext("{*}title") == label,
            f"badge label disagrees with measured verdict for {r['project']}",
        )
        require(
            [e.text for e in svg.findall(".//{*}text")] == label.split(": "),
            f"visible badge disagrees with measured verdict for {r['project']}",
        )


def verify(root, *, check_badges=True):
    meta = json.loads((root / "latest.json").read_text())
    index = json.loads((root / "index.json").read_text())
    coverage, commits = meta["coverage"], meta["commits"]
    projects = index["projects"]
    require(
        len(projects)
        == coverage["indexed"]
        == len({p["id"] for p in projects.values()}),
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
    require(
        len(index.get("deferred", {})) == meta["inspection_pending"],
        "wrong inspection count",
    )
    backlog = set(meta["backlog"])
    delayed = backlog | set(index.get("deferred", {}))
    delayed.update(n for n, p in projects.items() if commits.get(n) != p["sha"])
    require(
        len(projects.keys() - commits.keys())
        == coverage["waiting"].get("first-check-queued", 0),
        "unreported project missing from queue",
    )
    for mode, filename in (("original", "index.html"), ("trial", "trial.html")):
        rows = [
            json.loads(line)
            for line in (root / (mode + ".jsonl")).read_text().splitlines()
        ]
        require(
            len(rows) == len(commits)
            and {row["project"]: row["commit"] for row in rows} == commits,
            f"{mode} measured commits disagree",
        )
        require(
            all(
                [cell["version"] for cell in row["rows"]] == meta["versions"]
                for row in rows
            ),
            f"{mode} compiler order disagrees",
        )
        require(
            report.stats(rows)
            == (meta if mode == "original" else meta["trial"])["metrics"],
            f"{mode} metrics disagree",
        )
        if check_badges and meta.get("badges"):
            verify_badges(root, mode, rows)
        cards = CARD.findall((root / filename).read_text())
        require(
            len(cards) == len(commits) and {n: sha for n, sha, _ in cards} == commits,
            f"{mode} missing, duplicate or incorrect project link",
        )
        require(
            {n for n, _, label in cards if label == "Waiting"}
            == delayed & commits.keys(),
            f"{mode} stale card label",
        )
        labels = Counter(label for _, _, label in cards)
        require(
            labels["Checked"] <= coverage["checked"]
            and labels["Reused"] <= coverage["reused"],
            f"{mode} inconsistent provenance",
        )
    given = (
        json.loads((root / "inputs.json").read_text())
        if (root / "inputs.json").is_file()
        else {}
    )
    require(given.keys() <= commits.keys(), "provenance outside the published rows")
    for record in given.values():
        for mirror in record["mirrors"]:
            require(
                re.fullmatch("[0-9a-f]{40}", mirror["commit"])
                and (
                    mirror["status"] != "mirrored"
                    or re.fullmatch("[0-9a-f]{40}", mirror["tree"])
                ),
                "mirror without an immutable revision",
            )
    print(
        f"Verified {len(commits)} project pairs and {2 * meta['checks']} compiler verdicts"
    )


if __name__ == "__main__":
    verify(Path("site/live"))

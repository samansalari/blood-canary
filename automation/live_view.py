"""Presentation for the two live views. The Blood CLI owns the report cards."""

from html import escape
from pathlib import Path
import re
from string import Template

TEMPLATE = Template(Path(__file__).with_name("live_header.html").read_text())


def decorate(html, mode, title, note, meta, plan):
    marker = "<h1>Compatibility matrix</h1>"
    if marker not in html:
        raise ValueError("unexpected dashboard template")
    projects = plan["index"]["projects"]
    pending = plan["pending"]
    deferred = plan["index"].get("deferred", {})
    backlog = set(meta["backlog"])
    commits = meta["commits"]
    coverage = meta["coverage"]
    summary = meta if mode == "original" else meta["trial"]
    metrics = summary["metrics"].get("verdicts", {})
    delayed = {n for n in projects if commits.get(n) != projects[n]["sha"] or n in backlog}
    delayed.update(deferred)
    queue = []
    for name in sorted(delayed, key=str.lower):
        reason = "Awaiting check" if name not in commits else "Prior result displayed"
        if name in deferred:
            reason += " · inspection pending"
        queue.append(f"<li>{escape(name)} — {reason}</li>")
    exclusions = " · ".join(
        f"{count:,} {escape(key)}"
        for key, count in meta["discovery"]["skipped"].items()
        if key not in ("unavailable", "inspection-queued")
    )
    intro = TEMPLATE.substitute(
        title=escape(title),
        note=escape(note),
        date=meta["date"].replace("T", " ").replace("+00:00", " UTC"),
        versions=escape(" / ".join(meta["versions"])),
        run=meta["run"].split("-")[0],
        original="page" if mode == "original" else "false",
        trial="page" if mode == "trial" else "false",
        candidates=f"{meta['discovery']['candidates']:,}",
        queued=len(delayed),
        checked=coverage["checked"],
        reused=coverage["reused"],
        indexed=f"{coverage['indexed']:,}",
        published=f"{coverage['published']:,}",
        waiting="".join(queue) or "<li>No pending projects</li>",
        gaps=exclusions or "None",
        data=mode + ".jsonl",
        checks=f"{meta['checks']:,}",
        passed=metrics.get("pass", 0),
        failed=metrics.get("fail", 0),
        unknown=metrics.get("error", 0),
    )

    if meta.get("comparison") == "../comparison.html":
        intro = intro.replace("</nav>", '<a href="../comparison.html">Compare snapshots</a></nav>', 1)

    # Keep CLI output usable without JavaScript. Attach provenance to each card.
    def mark(match):
        name = match[1]
        label = "Waiting" if name in delayed else "Checked" if name in pending else "Reused"
        return match[0] + f"<small>{label}</small>"

    html = re.sub(
        r"<b><a href='https://github.com/([\w.-]+/[\w.-]+)/tree/[0-9a-f]{40}'>[^<]*</a></b>", mark, html
    )
    return (
        html.replace("Blood Canary · Compatibility", "Blood Canary · Live · " + escape(title))
        .replace(marker, intro)
        .replace("<p>Local compiler checks in supplied order. ", '<p class="guide">')
    )

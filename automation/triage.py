"""Render four independent Blood triage reports from the current local snapshots."""

import argparse
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import subprocess
import tempfile

REPO = "https://github.com/samansalari/blood-canary"
COMPANIONS = ("latest.json", "live/latest.json")
REPORTS = ("report.json", "report.md")
HEADER = (
    """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Regression triage · Blood Canary</title>
<style>
body{margin:auto;max-width:1050px;padding:24px 4% 80px;background:#f7f6f1;color:#191918;
font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}
a{color:inherit;text-underline-offset:3px}
nav,.links{display:flex;flex-wrap:wrap;gap:8px 18px;font-size:14px}
header{background:#171716;color:#faf8ec;padding:clamp(18px,4vw,40px);border-radius:12px;margin:16px 0}
header strong{color:#f5d547;font:700 13px monospace;letter-spacing:2px}
header strong:before{content:"";display:inline-block;width:9px;height:9px;background:#d64036;margin-right:10px}
h1{font-size:clamp(32px,5vw,56px);line-height:1.1;margin:12px 0}
header p{max-width:74ch;margin-bottom:0}
section{margin-top:32px;scroll-margin-top:12px;border-top:4px solid #191918}
h2{margin:12px 0 4px}
section p,.links{margin:6px 0 12px}
table{width:100%;text-align:right;border-collapse:collapse;font-size:14px;font-variant-numeric:tabular-nums}
td,th{border-bottom:1px solid #d2d0c7;padding:8px 3px}
th:first-child{text-align:left}
td:last-child{font-weight:bold;background:#f5d547}
ol{padding-left:24px}
li{padding:10px 0;border-bottom:1px solid #d2d0c7}
li p{font-size:14px;margin:5px 0}
summary{cursor:pointer;margin-top:1em;font-weight:600}
li span{display:inline-block;font-size:14px}
mark{display:inline-block;padding:1px 5px;border-radius:3px;background:#e5e3d6;color:#191918}
mark.compiler-candidate{background:#f5d547}
mark.migration-likely{background:#d7e7de}
@media(max-width:360px){table{font-size:12px}}
small{display:block;font:13px/1.6 monospace;color:#55544a}
</style></head>
"""
    + f"""<body><nav aria-label="Project"><a href="{REPO}#readme">Blood Canary</a>
<a href="../live/index.html">Live index</a><a href="../index.html">Pinned benchmark</a>
<a href="{REPO}/tree/main/docs/triage/trim-end-view">Reproduction · view_escapes</a>
<a href="report.md">Full report (Markdown)</a>
<a href="report.json">All transitions (JSON)</a>
<a href="SHA256SUMS">SHA-256 checksums</a></nav>
<header><strong>BLOOD CANARY / ANALYSIS</strong><h1>Regression triage</h1>
<p>A regression means the same commit passed on one compiler and failed on the next.
Pairs with an unknown result never count as regressions. A rejection alone does not establish a compiler bug.</p></header>
<p>Read each report separately. Projects can overlap, and the upgrade trial may regenerate locks.
Groups are ranked by affected projects, then distinct owners.</p>
"""
)


def count(n, noun):
    return f"{n:,} {noun}" + ("" if n == 1 else "s")


def group_html(group):
    items = group["items"]
    example = next(
        (row for row in items if row["project"] == group.get("representative")),
        items[0],
    )
    label = escape(group["label"])
    name, sha = example["project"], example["commit"]
    if not (
        re.fullmatch(r"[\w.-]+/[\w.-]+", name, re.ASCII)
        and re.fullmatch(r"[a-f0-9]{40}", sha)
    ):
        raise ValueError("Invalid example revision")
    signature = group["category"] + (" / " + group["code"] if group["code"] else "")
    return f"""<li><strong>{escape(signature)}</strong> <span>· {count(group["projects"], "project")} · {count(group["owners"], "owner")}</span>
<small>{escape(group["before"])} → {escape(group["after"])} · <mark class="{label}">{label}</mark></small>
<p>{escape(group["reason"])}</p>
Representative · <a href="https://github.com/{name}/tree/{sha}">{name} @ {sha[:7]}</a></li>"""


def section(key, title, source, meta, report):
    rows = "".join(
        f"""<tr><th scope="row">{escape(w["before"])} → {escape(w["after"])}</th>
<td>{w["pairs"]:,}</td><td>{w["unknown_pairs"]:,}</td><td>{w["regressions"]:,}</td></tr>"""
        for w in report["windows"]
    )
    groups = "".join(map(group_html, report["groups"]))
    details = (
        f"<ol>{groups}</ol>" if groups else "<p>No pass-to-rejection transitions.</p>"
    )
    if report.get("recoveries"):
        recovered = "".join(map(group_html, report["recoveries"]))
        details += f"<details><summary>Recovery groups ({len(report['recoveries'])})</summary><ol>{recovered}</ol></details>"
    return f"""<section id="{key}"><h2>{title}</h2>
<small>{escape(meta["date"])} · {escape(meta["platform"])}</small>
<p>{count(report["projects"], "project")} · {count(report["regressions"], "regression")} · {count(len(report["groups"]), "group")}</p>
<div class="links"><a href="{key}.json">All affected commits (JSON)</a>
<a href="../{source}">Source rows (JSONL)</a></div>
<table aria-label="{title} transitions"><thead><tr><th>Compiler pair</th><th>Pairs</th>
<th>Unknown</th><th>Regressions</th></tr></thead><tbody>{rows}</tbody></table>
{details}</section>
"""


def inputs(site):
    for cohort, label, folder in (
        ("live", "Live index", site / "live"),
        ("benchmark", "Benchmark", site),
    ):
        meta = json.loads((folder / "latest.json").read_bytes())
        if not meta["versions"] or not re.fullmatch(
            r"[0-9]+\.[0-9]+\.[0-9]+", meta["versions"][-1]
        ):
            raise ValueError("Invalid release")
        tip = meta["versions"][-1]
        for mode, name, suffix in (
            ("trial", "Upgrade trial", "-trial"),
            ("original", "Original locks", ""),
        ):
            key, title = f"{cohort}-{mode}", f"{label} · {name}"
            source = (
                f"live/{mode}.jsonl"
                if cohort == "live"
                else f"history/{tip}{suffix}.jsonl"
            )
            yield key, title, source, meta


def manifest(checksums):
    return "".join(
        f"{digest}  {name}\n" for name, digest in sorted(checksums.items())
    ).encode()


def verify_manifest(site: Path):
    """Compare fixed source and report paths. No paths are read from the manifest."""
    names = [*COMPANIONS, "triage/index.html", *("triage/" + r for r in REPORTS)]
    for key, _, source, _ in inputs(site):
        names.extend([source, f"triage/{key}.json"])
    expected = manifest(
        {name: sha256((site / name).read_bytes()).hexdigest() for name in names}
    )
    if (site / "triage/SHA256SUMS").read_bytes() != expected:
        raise ValueError("Stale triage manifest. Rebuild with automation/triage.py.")


def build(binary, site):
    outputs, links, sections, pairs = {}, [], [], []
    checksums = {
        name: sha256((site / name).read_bytes()).hexdigest() for name in COMPANIONS
    }
    for key, title, source, meta in inputs(site):
        path = site / source
        pairs += [key.replace("-", "/"), str(path)]
        checksums[source] = sha256(path.read_bytes()).hexdigest()
        data = subprocess.check_output([binary, path])
        if checksums[source] != sha256(path.read_bytes()).hexdigest():
            raise ValueError(f"Source changed during triage: {source}")
        report = json.loads(data)
        if (
            report["schema"] != 1
            or report["versions"] != meta["versions"]
            or report["projects"] != meta["repositories"]
        ):
            raise ValueError(f"Snapshot mismatch in {source}")
        outputs[key + ".json"] = data
        links.append(f'<a href="#{key}">{title}</a>')
        sections.append(section(key, title, source, meta, report))
    nav = '<nav aria-label="Reports">' + "".join(links) + "</nav>"
    outputs["index.html"] = (
        HEADER + nav + "<main>" + "".join(sections) + "</main></body></html>\n"
    ).encode()
    # Rebuild the combined report instead of trusting the copy on disk. Its labels,
    # owners and representatives have no source but the reader, so a checksum alone
    # would accept an edited file whose manifest line was updated to match.
    with tempfile.TemporaryDirectory() as scratch:
        subprocess.check_output([binary, scratch, *pairs])
        for name in REPORTS:
            outputs[name] = (Path(scratch) / name).read_bytes()
    for name, data in outputs.items():
        checksums["triage/" + name] = sha256(data).hexdigest()
    outputs["SHA256SUMS"] = manifest(checksums)
    return outputs


def link_dashboards(site):
    """Attach each existing dashboard to its own section without rebuilding any cards."""
    for cohort, folder, prefix, marker in (
        (
            "live",
            site / "live",
            "../",
            '<a href="../index.html">Pinned benchmark ↗</a>',
        ),
        ("benchmark", site, "", '<a href="latest.json">Statistics</a>'),
    ):
        for mode, page in (("original", "index.html"), ("trial", "trial.html")):
            path = folder / page
            if not path.is_file():
                continue
            html = path.read_text()
            href = f"{prefix}triage/index.html#{cohort}-{mode}"
            if f'href="{href}"' in html:
                continue
            if marker not in html:
                raise ValueError(f"Missing dashboard navigation in {path}")
            link = f'<a href="{href}">Regression triage</a>'
            separator = " · " if cohort == "benchmark" else ""
            path.write_text(html.replace(marker, marker + separator + link, 1))


def publish(binary, site, check=False):
    outputs = build(binary, site)
    folder = site / "triage"
    if check:
        for name, data in outputs.items():
            path = folder / name
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError(f"Missing or stale triage output: {path}")
        return
    link_dashboards(site)
    folder.mkdir(exist_ok=True)
    for name, data in outputs.items():
        (folder / name).write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "binary", type=Path, help="Path to the compiled canary-triage executable"
    )
    parser.add_argument(
        "--check", action="store_true", help="Compare all outputs without writing"
    )
    args = parser.parse_args()
    try:
        publish(args.binary.resolve(), Path("site"), args.check)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError) as exc:
        parser.exit(1, f"Triage failed: {exc}\n")
    print("Verified site/triage" if args.check else "Wrote site/triage")

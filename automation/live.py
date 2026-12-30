"""Live ecosystem index: every public Blood project that discovery can validate.

Resolve GitHub topics, README hits, manifest search, catalog and benchmark names to public
default-branch commits. Validate bounded trees, then schedule projects with missing, changed
or retryable measurements. The pinned benchmark remains independent.
"""

from collections import Counter
import concurrent.futures
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import scan
import manifest_seeds
import report
from live_view import decorate

ROOT = Path("site/live")
PLAN = Path("live-plan.json")
MODES = ("original", "trial")
SHARDS = 32  # sequential parts, two concurrent projects per part
BATCH = SHARDS * 100  # projects checked per run, up to 100 per part. The rest wait for the next run
INSPECTIONS = 700  # recursive tree lookups per run, upper bound on local API use
TOPICS = ("blood-lang", "bloodlang", "blood-language")
README_TERMS = ("anomalyco/blood", "package.blood", "workspace.blood")
CATALOG = "neiii/awesome-blood"
EPOCH = date(2008, 1, 1)
FIELDS = """databaseId nameWithOwner isArchived isFork isPrivate diskUsage
  defaultBranchRef { target { ... on Commit { oid tree { entries { name type } } } } }"""
SEARCH = (
    """query($q:String!,$cursor:String) {
  search(query:$q,type:REPOSITORY,first:50,after:$cursor) {
    repositoryCount pageInfo { hasNextPage endCursor } nodes { ... on Repository { %s } }
  }
}"""
    % FIELDS
)
REASON = "root manifest and Blood source in a bounded tree"


def graphql(query, tolerate=(), **variables):
    """One GraphQL answer. An error outside `tolerate` means the answer is incomplete."""
    args = ["gh", "api", "graphql", "-f", "query=" + query]
    for key, value in variables.items():
        if value is not None:
            args += ["-f", f"{key}={value}"]
    for wait in (0, 20, 60):
        time.sleep(wait)
        try:
            response = json.loads(subprocess.run(args, capture_output=True, text=True, timeout=90).stdout)
        except (ValueError, subprocess.SubprocessError):
            continue
        if response.get("data") and all(e.get("type") in tolerate for e in response.get("errors", [])):
            return response["data"]
    raise ValueError("incomplete discovery")


def search_page(query, cursor):
    return graphql(SEARCH, q=query, cursor=cursor)["search"]


def lookup_page(names):
    """Metadata for named repositories. A renamed one answers under its current name, a missing one is absent."""
    body = " ".join(
        "r%d: repository(owner:%s,name:%s) { %s }" % (i, *map(json.dumps, name.split("/")), FIELDS)
        for i, name in enumerate(names)
    )
    return [repo for repo in graphql("query { " + body + " }", tolerate=("NOT_FOUND",)).values() if repo]


def read_catalog():
    return subprocess.check_output(
        ["gh", "api", "-H", "Accept: application/vnd.github.raw", f"repos/{CATALOG}/contents/projects.json"],
        timeout=60,
    )


def inspect(name, sha):
    # Resolve the tree from the same commit, even if HEAD moves after discovery.
    try:
        tree = json.loads(
            subprocess.check_output(
                ["gh", "api", f"repos/{name}/git/trees/{sha}?recursive=1"],
                timeout=45,
                stderr=subprocess.DEVNULL,
            )
        )
    except (ValueError, subprocess.SubprocessError):
        return "unavailable"
    return tree_status(tree)


def tree_status(tree):
    """'ok', or why a source tree cannot be checked safely and completely."""
    entries = tree["tree"]
    if tree["truncated"] or len(entries) >= 30000 or sum(e.get("size", 0) for e in entries) > 38_000_000:
        return "unbounded-tree"
    if any(e["mode"] in ("120000", "160000") for e in entries):
        return "links-or-submodules"
    if not any(
        e["type"] == "blob"
        and e["path"].endswith(".blood")
        and e["path"].split("/")[-1] not in ("package.blood", "workspace.blood")
        for e in entries
    ):
        return "no-blood-source"
    return "ok"


def search(topic, page, start, end, *, readme=False):
    """Every repository with a topic created in a date range. GitHub returns at most 1,000 results
    for one query, so a fuller range is split until each part fits."""

    def stamp(value):
        return value.isoformat() + ("Z" if isinstance(value, datetime) else "")

    term = f'"{topic}" in:readme' if readme else f"topic:{topic}"
    query = f"{term} fork:false archived:false created:{stamp(start)}..{stamp(end)}"
    result = page(query, None)
    total = result["repositoryCount"]
    if total > 1000:
        if start == end and type(start) is date:
            start = datetime.combine(start, datetime.min.time())
            end = start + timedelta(days=1, seconds=-1)
        if start == end:
            raise ValueError("incomplete discovery")
        unit = timedelta(seconds=1) if isinstance(start, datetime) else timedelta(days=1)
        middle = start + ((end - start) // unit // 2) * unit
        yield from search(topic, page, start, middle, readme=readme)
        yield from search(topic, page, middle + unit, end, readme=readme)
        return
    seen, cursors = 0, set()
    while True:
        seen += len(result["nodes"])
        yield from filter(None, result["nodes"])
        if not result["pageInfo"]["hasNextPage"]:
            break
        cursor = result["pageInfo"]["endCursor"]
        if not cursor or cursor in cursors or not result["nodes"]:
            raise ValueError("stalled discovery cursor")
        cursors.add(cursor)
        result = page(query, cursor)
    if seen < total:
        raise ValueError("incomplete discovery")


def catalog(text):
    """GitHub repositories the catalog names, whatever page of them it links to."""
    names = {}  # GitHub names are case-insensitive, so the first spelling stands for all of them
    for project in json.loads(text)["projects"]:
        match = re.match(
            r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/|$)",
            str(project.get("url")),
        )
        if match and match[2] not in (".", ".."):
            names.setdefault((match[1] + "/" + match[2]).lower(), match[1] + "/" + match[2])
    if len(names) < 20:
        raise ValueError("incomplete discovery")
    return [names[key] for key in sorted(names)]


def excluded():
    lines = Path("automation/live-exclude.tsv").read_text().splitlines()
    return {line.split("\t")[0].lower() for line in lines if line and not line.startswith("#")}


def classify(repo, banned):
    """Why a repository stays out of the index, or None. Reads GitHub metadata only."""
    name = repo["nameWithOwner"]
    if not re.fullmatch("[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", name) or name.split("/")[1] in (".", ".."):
        return "invalid-name"
    for flag, reason in (("isPrivate", "private"), ("isFork", "fork"), ("isArchived", "archived")):
        if repo[flag]:
            return reason
    if name.lower() in banned:
        return "excluded"
    head = (repo["defaultBranchRef"] or {}).get("target") or {}
    if not re.fullmatch("[0-9a-f]{40}", head.get("oid", "")):
        return "empty"
    if (repo.get("diskUsage") or 0) > 40000:
        return "oversized"
    if not {"package.blood", "workspace.blood"} & {
        f["name"] for f in head["tree"]["entries"] if f["type"] == "blob"
    }:
        return "no-root-manifest"
    return None


def discover(
    previous,
    today,
    page=search_page,
    lookup=lookup_page,
    read=read_catalog,
    look=inspect,
    seeds=(),
    manifests=(),
):
    """The index for today: accepted projects pinned to a commit, and a count for every reason to skip.

    `previous` is the last published index. A tree already judged at the same commit is not fetched again.
    """
    found = {}  # GitHub's numeric ID is the identity, so a renamed or re-cased repository appears once

    def note(repo, source):
        found.setdefault(repo["databaseId"], (repo, set()))[1].add(source)

    def collect(term):
        return list(search(term, page, EPOCH, today, readme=term in README_TERMS))

    terms = TOPICS + README_TERMS
    with concurrent.futures.ThreadPoolExecutor(3) as pool:
        for term, repos in zip(terms, pool.map(collect, terms)):
            for repo in repos:
                note(repo, ("readme:" if term in README_TERMS else "topic:") + term)

    # These sources supply names, never trusted commits. Resolve them once per name.
    by_name = {r["nameWithOwner"].lower(): labels for r, labels in found.values()}
    for source, names in [
        ("catalog:" + CATALOG, catalog(read())),
        ("benchmark-name", seeds),
        ("manifest-search", manifests),
    ]:
        missing = []
        for name in names:
            if name.lower() in by_name:
                by_name[name.lower()].add(source)
            else:
                missing.append(name)
        for i in range(0, len(missing), 40):
            for repo in lookup(missing[i : i + 40]):
                note(repo, source)
                by_name[repo["nameWithOwner"].lower()] = found[repo["databaseId"]][1]
    counts = Counter(source for _, sources in found.values() for source in sources)

    banned, known, judged = excluded(), previous.get("projects", {}), previous.get("rejected", {})
    projects, rejected, skipped, queue = {}, {}, Counter(), []
    by_id = {p["id"]: p for p in known.values() if "id" in p}
    deferred = {}
    prior_queue = previous.get("deferred", {})
    for repo, sources in sorted(found.values(), key=lambda pair: pair[0]["nameWithOwner"].lower()):
        reason = classify(repo, banned)
        if reason:
            skipped[reason] += 1
            continue
        name, sha = repo["nameWithOwner"], repo["defaultBranchRef"]["target"]["oid"]
        prior = by_id.get(repo["databaseId"], known.get(name, {}))
        if prior.get("id", repo["databaseId"]) != repo["databaseId"]:
            prior = {}
        entry = dict(
            id=repo["databaseId"],
            sha=sha,
            sources=sorted(sources),
            reason=REASON,
            first_seen=prior.get("first_seen", today.isoformat()),
        )
        if prior.get("sha") == sha:
            projects[name] = entry
        elif judged.get(name, [None])[0] == sha:
            rejected[name] = judged[name]
            skipped[judged[name][1]] += 1
        else:
            queue.append((name, entry))
    # Inspect previously deferred trees first, even if new names sort earlier.
    priority = {name: i for i, name in enumerate(prior_queue)}
    queue.sort(key=lambda item: priority.get(item[0], len(priority)))
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        verdicts = list(pool.map(lambda item: look(item[0], item[1]["sha"]), queue[:INSPECTIONS]))
    if verdicts.count("unavailable") > max(3, len(verdicts) // 20):
        raise ValueError("incomplete discovery")
    for (name, entry), verdict in zip(queue, verdicts + ["inspection-queued"] * len(queue[INSPECTIONS:])):
        if verdict == "ok":
            projects[name] = entry
        elif verdict in ("unavailable", "inspection-queued"):
            deferred[name] = dict(sha=entry["sha"], reason=verdict)
            if name in known and known[name].get("id", entry["id"]) == entry["id"]:
                projects[name] = known[name]
            else:
                skipped[verdict] += 1
        else:
            skipped[verdict] += 1
            if verdict not in ("unavailable", "inspection-queued"):
                rejected[name] = [entry["sha"], verdict]
    # An empty or sharply smaller answer is an API problem until a person says otherwise.
    if not counts["topic:" + TOPICS[0]] or not projects or len(projects) < len(known) * 0.6:
        raise ValueError("partial discovery, retaining previous index")
    return dict(
        schema=1,
        date=today.isoformat(),
        sources=dict(sorted(counts.items())),
        candidates=len(found),
        projects=dict(sorted(projects.items(), key=lambda item: item[0].lower())),
        rejected=rejected,
        deferred=deferred,
        skipped=dict(sorted(skipped.items())),
    )


def load(path):
    return json.loads(path.read_text()) if path.is_file() else None


def published(latest, mode):
    """Rows of the last publication by project."""
    path = (
        (latest or {}).get("data") if mode == "original" else ((latest or {}).get("trial") or {}).get("data")
    )
    if not path or not re.fullmatch(r"[\w./-]+", path) or ".." in path or path.startswith("/"):
        return {}
    if not (ROOT / path).is_file():
        return {}
    records = {}
    for line in (ROOT / path).read_text().splitlines():
        record = json.loads(line)
        if record["project"] in records:
            raise ValueError("duplicate cached project")
        records[record["project"]] = record
    return records


def toolchains(benchmark):
    releases = json.loads(
        subprocess.check_output(
            ["gh", "api", "--paginate", "--slurp", "repos/anomalyco/blood/releases?per_page=100"], timeout=90
        )
    )
    target = benchmark["versions"][-1]
    eligible = [
        r
        for group in releases
        for r in group
        if re.fullmatch(r"v\d+\.\d+\.\d+", r["tag_name"])
        and tuple(map(int, r["tag_name"][1:].split("."))) <= tuple(map(int, target.split(".")))
    ]
    versions = scan.plan(eligible, {r["tag_name"][1:] for r in eligible}, True)
    if list(versions) != benchmark["versions"]:
        raise ValueError("compiler set differs from benchmark")
    return versions


# Change the epoch when the measurement contract (not the dashboard) changes.
MEASUREMENT = "linux-x86_64/offline-v1"
RETRY = {
    "worker-error", "resource", "timeout", "process", "invalid-output",
    "mirror-unavailable", "member-unavailable", "compiler-store",
}


def fingerprints(projects, versions):
    mirrors = {}
    for line in Path("automation/mirrors.tsv").read_text().splitlines():
        mirrors.setdefault(line.split()[0], []).append(line)
    # Hash the code that produces verdicts. Presentation-only changes need no workers.
    files = [Path("automation") / f for f in ("worker.py", "scan.py", "report.py", "members.py")]
    files += sorted(p for p in Path(".").glob("*.blood") if p.name != "publish.blood")
    code = [(str(p), hashlib.sha256(p.read_bytes()).hexdigest()) for p in files]
    base = [MEASUREMENT, code, scan.BUILDER, scan.IMAGE, list(versions.items())]

    def digest(name, entry):
        data = [
            base,
            entry["sha"],
            sorted(mirrors.get(name, [])),
            scan.members.RECIPES.get((name, entry["sha"])),
        ]
        return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()

    return {name: digest(name, entry) for name, entry in projects.items()}


def select(index, latest, old, versions, replay=False, *, full_replay=False):
    projects = index["projects"]
    keys = fingerprints(projects, versions)
    prior = (latest or {}).get("inputs", {})
    retried = set((latest or {}).get("retried", []))
    queue = {}
    retry = {}
    for name, entry in projects.items():
        pair = [old[m].get(name) for m in MODES]
        if not all(pair):
            queue[name] = "new"
        elif any(row.get("commit") != entry["sha"] for row in pair):
            queue[name] = "revision"
        elif prior.get(name) != keys[name] or any(
            [r["version"] for r in row["rows"]] != list(versions) for row in pair
        ):
            queue[name] = "inputs"
        elif replay:
            queue[name] = "replay"
        elif name not in retried and any(r["category"] in RETRY for row in pair for r in row["rows"]):
            retry[name] = "retry"
    # A broken worker must never monopolise the queue ahead of unmeasured work.
    order = (latest or {}).get("backlog", [])
    names = [n for n in order if n in queue]
    scheduled = set(names)
    names.extend(n for n in queue if n not in scheduled and queue[n] == "new")
    names.extend(n for n in queue if n not in scheduled and queue[n] != "new")
    names.extend(retry)
    if replay:
        names.sort(
            key=lambda n: all(
                r["verdict"] != "error" for mode in MODES for r in old[mode].get(n, {}).get("rows", [])
            )
        )
    chosen = names if replay and full_replay else names[:BATCH]
    reasons = {**queue, **retry}
    return dict(
        pending={n: projects[n]["sha"] for n in chosen},
        inputs=keys,
        backlog=names[len(chosen):],
        retried=sorted(((retried & projects.keys()) - set(chosen)) | (set(retry) & set(chosen))),
        reasons={n: reasons[n] for n in chosen},
    )


def prepare(*, full_replay=False):
    benchmark = json.loads(Path("site/latest.json").read_text())
    latest = load(ROOT / "latest.json")
    queued = (
        not latest
        or "coverage" not in latest
        or latest["coverage"]["waiting"]
        or latest.get("retry_pending")
        or latest.get("backlog")
        or latest.get("inspection_pending")
        or latest["discovery"]["skipped"].get("inspection-queued")
    )
    if (
        os.getenv("DRAIN_LIVE") == "true"
        and not queued
        and latest["benchmark_run"] == benchmark["run"]
    ):
        return
    versions = toolchains(benchmark)
    previous = load(ROOT / "index.json") or {}
    old = {mode: published(latest, mode) for mode in MODES}
    replay = full_replay or os.getenv("REPLAY_LIVE") == "true"
    plan = dict(versions=versions)
    resume = os.getenv("RESUME_LIVE") == "true"
    # Drain work against the same cohort. A new release or an incomplete tree
    # search still needs discovery, as does the manifest refresh.
    if (
        os.getenv("DRAIN_LIVE") == "true"
        and latest
        and latest.get("layout") == 2
        and latest["benchmark_run"] == benchmark["run"]
        and not latest.get("inspection_pending")
    ):
        resume = True
    if resume and replay:
        raise ValueError("choose resume or replay")
    if replay:
        if not previous.get("projects") or not latest or not latest.get("commits"):
            raise ValueError("invalid live replay inputs")
        # Never replay an unmeasured head in place of a published commit.
        index = previous
        plan["replay_of"] = latest["run"]
        selected = {"projects": {n: dict(sha=s) for n, s in latest["commits"].items()}}
        plan.update(select(selected, latest, old, versions, True, full_replay=full_replay))
    else:
        if resume:
            index = previous
            if (
                not index.get("projects")
                or index.get("deferred")
                or index.get("skipped", {}).get("inspection-queued")
            ):
                raise ValueError("finish discovery before resuming")
        else:
            seeds = (
                previous.get("manifest_seeds")
                or Path("automation/manifest-seeds.txt").read_text().splitlines()
            )
            source = previous.get("manifest_source", "checked-in")
            if os.getenv("REFRESH_MANIFESTS") == "true":
                try:
                    refreshed = manifest_seeds.refresh()
                    if len(refreshed) < 0.8 * len(seeds):
                        raise ValueError("short code search")
                    seeds = refreshed
                    source = "code-search"
                except (ValueError, subprocess.SubprocessError):
                    print("Manifest search unavailable, revalidating saved names", file=sys.stderr)
                    source = "cached"

            index = discover(
                previous, datetime.now(timezone.utc).date(), seeds=scan.sources(), manifests=seeds
            )
            index.update(manifest_seeds=seeds, manifest_source=source)
        plan.update(select(index, latest, old, versions))
    plan["index"] = index
    todo = plan["pending"]
    # Persist metadata-only changes and completed inspections without launching workers.
    changed = any(index.get(k) != previous.get(k) for k in set(index) | set(previous) if k != "date")
    work = (
        bool(todo)
        or changed
        or not latest
        or latest["benchmark_run"] != benchmark["run"]
        or latest.get("layout") != 2
    )
    PLAN.write_text(json.dumps(plan))
    print("versions=" + json.dumps(versions, separators=(",", ":")))
    print(f"pending={len(todo)}")
    print("work=" + str(work).lower())
    print("parts=" + json.dumps(list(range(min(SHARDS, len(todo)))), separators=(",", ":")))

    return work

def link_benchmark(site):
    # The benchmark can predate the first live deployment.
    for filename in ("index.html", "trial.html"):
        path = site / filename
        html = path.read_text()
        marker = '<a href="latest.json">Statistics</a>'
        page = html.replace('href="live/"', 'href="live/index.html"')
        if 'href="live/index.html"' not in page:
            if marker not in page:
                raise ValueError("missing benchmark navigation")
            page = page.replace(marker, marker + ' · <a href="live/index.html">Live index</a>', 1)
        if page != html:
            path.write_text(page)


def changes(before, after, run, day):
    """Verdict changes between two publications of one mode, with the only cause the data can support."""
    for record in after:
        old = before.get(record["project"])
        if not old:
            continue
        earlier = {r["version"]: r for r in old["rows"]}
        for row in record["rows"]:
            was = earlier.get(row["version"])
            if was and was["verdict"] != row["verdict"]:
                moved = old.get("commit") != record["commit"]
                # The same compiler version judged both, so a compiler change is never the cause here.
                yield dict(
                    run=run,
                    date=day,
                    project=record["project"],
                    version=row["version"],
                    before=[was["verdict"], was["category"]],
                    after=[row["verdict"], row["category"]],
                    commits=[old.get("commit"), record["commit"]],
                    cause="project-revision" if moved else "recheck-of-same-revision",
                )


def assemble(plan, parts, old):
    """Rows to publish: fresh ones for the projects checked now, the last rows for the rest."""
    index, todo, versions = plan["index"], plan["pending"], list(plan["versions"])
    cells = {}
    for i, part in enumerate(parts):
        if set(part) != set(list(todo)[i::SHARDS]):
            raise ValueError("wrong live shard")
        cells.update(part)
    if set(cells) != set(todo):
        raise ValueError("wrong live shard")
    records, waiting, reused = {mode: [] for mode in MODES}, Counter(), 0
    for name, entry in index["projects"].items():
        if name in cells:
            for mode in MODES:
                records[mode].append(
                    dict(report.report(name, versions, cells[name], mode), commit=todo[name])
                )
        elif (
            name in old["original"]
            and name in old["trial"]
            and old["original"][name].get("commit") == old["trial"][name].get("commit")
            and old["original"][name].get("commit")
        ):
            reused += 1
            if old["original"][name]["commit"] != entry["sha"]:
                waiting["newer-revision-queued"] += 1
            elif name in plan.get("backlog", []):
                waiting["recheck-queued"] += 1
            for mode in MODES:
                records[mode].append(old[mode][name])
        else:
            waiting["first-check-queued"] += 1
    for mode in MODES:
        fresh = [r for r in records[mode] if r["project"] in cells]
        for i, version in enumerate(versions):
            if any(
                len(r["rows"]) != len(versions) or r["rows"][i]["version"] != version for r in records[mode]
            ):
                raise ValueError("stale compiler set")
            if sum(r["rows"][i]["category"] == "worker-error" for r in fresh) > max(2, len(fresh) // 20):
                raise ValueError("unhealthy live index")
        if not any(row["verdict"] != "error" for r in records[mode] for row in r["rows"]):
            raise ValueError("unhealthy live index")
    coverage = dict(
        indexed=len(index["projects"]),
        published=len(records["original"]),
        checked=len(cells),
        reused=reused,
        waiting={k: v for k, v in sorted(waiting.items()) if v},
    )
    return records, coverage


def columns(records, versions):
    return [
        dict(Counter(r["rows"][i]["verdict"] for r in records), version=v) for i, v in enumerate(versions)
    ]


def render():
    plan = json.loads(PLAN.read_text())
    versions = list(plan["versions"])
    benchmark = json.loads(Path("site/latest.json").read_text())
    if versions != benchmark["versions"]:
        raise ValueError("invalid live metadata")
    run = os.environ["CANARY_RUN_ID"] + "-1"
    if not re.fullmatch(r"\d+-\d+", run):
        raise ValueError("bad run")
    latest = load(ROOT / "latest.json")
    old = {mode: published(latest, mode) for mode in MODES}
    same = (
        latest
        and latest["versions"] == versions
        and latest.get("toolchains", plan["versions"]) == plan["versions"]
    )
    parts = [json.loads(Path(f"part-{i}.json").read_text()) for i in range(min(SHARDS, len(plan["pending"])))]
    records, coverage = assemble(plan, parts, old if same else {mode: {} for mode in MODES})
    index, now = plan["index"], datetime.now(timezone.utc)
    ROOT.mkdir(parents=True, exist_ok=True)
    for mode in MODES:
        (ROOT / f"{mode}.jsonl").write_text(
            "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in records[mode])
        )
        moved = list(changes(old[mode], records[mode], run, now.date().isoformat()))
        with (ROOT / "changes.jsonl").open("a") as log:
            log.writelines(json.dumps(dict(c, mode=mode), separators=(",", ":")) + "\n" for c in moved)
    (ROOT / "index.json").write_text(json.dumps(index, indent=1) + "\n")
    # What each project was given. A reused row keeps the record of the run that measured it.
    given = load(ROOT / "inputs.json") or {}
    given = {n: v for n, v in given.items() if n not in plan["pending"]}
    given.update(report.provenance({n: c for part in parts for n, c in part.items()}))
    given = {n: given[n] for n in sorted(given) if n in index["projects"]}
    (ROOT / "inputs.json").write_text(json.dumps(given, indent=1) + "\n")
    # The first keys are the contract of the earlier rolling sample: paths resolve relative to live/.
    meta = dict(
        schema=1,
        cohort="live",
        mode="original",
        platform="linux-x86_64",
        source="GitHub topics "
        + ", ".join(TOPICS)
        + f" plus README and manifest search, benchmark names and the {CATALOG} catalog: "
        + REASON,
        run=run,
        benchmark_run=benchmark["run"],
        versions=versions,
        repositories=coverage["published"],
        checks=coverage["published"] * len(versions),
        commits={r["project"]: r["commit"] for r in records["original"]},
        date=now.isoformat(timespec="seconds"),
        metrics=report.stats(records["original"]),
        data="original.jsonl",
        trial=dict(metrics=report.stats(records["trial"]), data="trial.jsonl"),
        index="index.json",
        provenance="inputs.json",
        badges="badge/{original,trial}/OWNER/REPOSITORY.svg",
        changes="changes.jsonl",
        history="history.jsonl",
        discovery=dict(sources=index["sources"], candidates=index["candidates"], skipped=index["skipped"]),
        coverage=coverage,
    )
    current = set(plan["pending"])
    prior = (latest or {}).get("inputs", {})
    keys = plan.get("inputs") or fingerprints(index["projects"], plan["versions"])
    meta.update(
        layout=2,
        inputs={n: keys[n] if n in current else prior.get(n) for n in meta["commits"]},
        inspection_pending=len(index.get("deferred", {})),
        backlog=plan.get("backlog", []),
        toolchains=plan["versions"],
        retried=plan.get("retried", []),
        reasons=Counter(plan.get("reasons", {}).values()),
    )
    meta["retry_pending"] = sum(
        a["project"] not in meta["retried"]
        and any(r["category"] in RETRY for row in (a, b) for r in row["rows"])
        for a, b in zip(records["original"], records["trial"])
    )
    if plan.get("replay_of"):
        meta["replay_of"] = plan["replay_of"]
    (ROOT / "latest.json").write_text(json.dumps(meta, indent=2) + "\n")
    with (ROOT / "history.jsonl").open("a") as log:
        log.write(
            json.dumps(
                dict(
                    run=run,
                    date=meta["date"],
                    versions=versions,
                    coverage=coverage,
                    columns={mode: columns(records[mode], versions) for mode in MODES},
                ),
                separators=(",", ":"),
            )
            + "\n"
        )
    draw(meta, plan)


def redraw():
    """Refresh presentation only. Preserve the original measurement run and per-card status."""
    from verify_live import CARD
    meta = load(ROOT / "latest.json")
    index = load(ROOT / "index.json")
    cards = CARD.findall((ROOT / "index.html").read_text())
    if len(cards) != meta["repositories"] or {n:sha for n,sha,_ in cards} != meta["commits"]:
        raise ValueError("cannot reconstruct original card provenance")
    pending = {name:sha for name,sha,label in cards if label=="Checked"}
    draw(meta, dict(index=index,pending=pending))
    meta["badges"] = "badge/{original,trial}/OWNER/REPOSITORY.svg"
    (ROOT / "latest.json").write_text(json.dumps(meta,indent=2)+"\n")


def draw(meta, plan):
    for mode, filename, title, note in (
        ("original", "index.html", "Original locks", "Each project is checked with the lock it ships."),
        (
            "trial",
            "trial.html",
            "Upgrade trial",
            "Blocked checks are retried in a disposable copy with a "
            "refreshed lock. A pass here does not certify the shipped lock.",
        ),
    ):
        html = subprocess.check_output(
            [
                "./canary",
                "dashboard",
                ROOT / f"{mode}.jsonl",
                f"{report.PAGES}/live/badge/{mode}",
                "https://github.com",
            ],
            text=True,
        )
        # The bundled page stays usable offline. Markdown snippets point to public SVG files.
        html = html.replace(f"src='{report.PAGES}/live/badge/", "src='badge/")
        (ROOT / filename).write_text(decorate(html, mode, title, note, meta, plan))
    report.badges(ROOT)
    link_benchmark(ROOT.parent)

import contextlib
import io
import unittest
from unittest.mock import patch
from datetime import date
import json
import os
from pathlib import Path
import tempfile

import live
import verify_live

TODAY = date(2026, 12, 30)
RECORDED = json.loads(Path("automation/fixtures/live.json").read_text())
SHA, NEXT = "a" * 40, "b" * 40


def repository(name, number=None, sha=SHA, **changes):
    return dict(
        dict(
            databaseId=number or abs(hash(name)),
            nameWithOwner=name,
            isArchived=False,
            isFork=False,
            isPrivate=False,
            diskUsage=10,
            defaultBranchRef={
                "target": {"oid": sha, "tree": {"entries": [{"name": "package.blood", "type": "blob"}]}}
            },
        ),
        **changes,
    )


def pages(*nodes, total=None):
    """A search that answers every topic and date range with the same single page."""
    return lambda query, cursor: dict(
        repositoryCount=len(nodes) if total is None else total,
        nodes=list(nodes),
        pageInfo={"hasNextPage": False, "endCursor": None},
    )


def catalogue(*names):
    listed = [dict(url="https://github.com/" + n) for n in names] + [
        dict(url=f"https://github.com/pad/p{i}") for i in range(20)
    ]
    return lambda: json.dumps(dict(projects=listed))


def discover(search, previous=None, lookup=lambda names: [], read=catalogue(), look=lambda name, sha: "ok"):
    return live.discover(previous or {}, TODAY, search, lookup, read, look)


def cell(verdict="pass", category="none", version=None):
    row = dict(version=version, verdict=verdict, category=category, evidence="", elapsed_ms=1)
    return dict(cold=row, original=row, trial=row, state="unchanged")


class RecordedDiscovery(unittest.TestCase):
    """Answers recorded from GitHub and the catalog, replayed without a network."""

    def run_recorded(self, previous=None, seen=None):
        def look(name, sha):
            if seen is not None:
                seen.append(name)
            return live.tree_status(RECORDED["trees"][name])

        search = lambda query, cursor: dict(
            repositoryCount=len(RECORDED["search"]) if "topic:blood-lang " in query else 0,
            nodes=RECORDED["search"] if "topic:blood-lang " in query else [],
            pageInfo={"hasNextPage": False},
        )
        wanted = {r["nameWithOwner"].lower(): r for r in RECORDED["lookup"]}
        return live.discover(
            previous or {},
            TODAY,
            search,
            lambda names: [wanted[n.lower()] for n in names if n.lower() in wanted],
            lambda: json.dumps(RECORDED["catalog"]),
            look,
        )

    def test_real_answers_give_a_pinned_ordered_index_with_reasons(self):
        index = self.run_recorded()
        self.assertEqual(
            list(index["projects"]),
            [
                "0xZKnw/blood-metal",
                "adonm/blood-aws",
                "ilyasakin/bloodpdf",
                "s-kris/transfuse",
                "vixhal-baraiya/microgpt-blood",
            ],
        )
        self.assertEqual(index["skipped"], {"archived": 1, "empty": 1, "no-root-manifest": 1, "oversized": 1})
        self.assertEqual(index["sources"], {"catalog:neiii/awesome-blood": 3, "topic:blood-lang": 6})
        self.assertEqual(index["candidates"], 9)
        entry = index["projects"]["adonm/blood-aws"]
        self.assertRegex(entry["sha"], "^[0-9a-f]{40}$")
        self.assertEqual(
            (entry["sources"], entry["first_seen"], entry["reason"]),
            (["catalog:neiii/awesome-blood"], "2026-12-30", live.REASON),
        )

    def test_second_run_reuses_every_judged_tree(self):
        first, seen = self.run_recorded(), []
        again = self.run_recorded(first, seen)
        self.assertEqual((seen, again["projects"]), ([], first["projects"]))

    def test_recorded_trees(self):
        for name, tree in RECORDED["trees"].items():
            self.assertEqual(live.tree_status(tree), "ok", name)


class Discovery(unittest.TestCase):
    def test_identity_is_the_repository_id_not_its_spelling(self):
        index = discover(
            pages(repository("owner/test", 7), repository("other/repo", 8)),
            lookup=lambda names: [repository("Owner/Renamed", 7)],
            read=catalogue("owner/old-name"),
        )
        self.assertEqual(list(index["projects"]), ["other/repo", "owner/test"])
        self.assertEqual(
            index["projects"]["owner/test"]["sources"],
            ["catalog:neiii/awesome-blood"]
            + sorted("readme:" + t for t in live.README_TERMS)
            + sorted("topic:" + t for t in live.TOPICS),
        )
        self.assertEqual(index["candidates"], 2)

    def test_every_exclusion_is_counted_by_reason(self):
        index = discover(
            pages(
                repository("a/ok"),
                repository("a/fork", isFork=True),
                repository("a/private", isPrivate=True),
                repository("a/archived", isArchived=True),
                repository("a/empty", defaultBranchRef=None),
                repository("a/big", diskUsage=40001),
                repository("anomalyco/blood"),
                repository("a/.."),
                repository(
                    "a/site",
                    defaultBranchRef={
                        "target": {
                            "oid": SHA,
                            "tree": {"entries": [{"name": "package.blood", "type": "tree"}]},
                        }
                    },
                ),
            )
        )
        self.assertEqual(list(index["projects"]), ["a/ok"])
        self.assertEqual(
            index["skipped"],
            {
                "archived": 1,
                "empty": 1,
                "excluded": 1,
                "fork": 1,
                "invalid-name": 1,
                "no-root-manifest": 1,
                "oversized": 1,
                "private": 1,
            },
        )

    def test_a_range_github_would_truncate_is_split_by_creation_date(self):
        asked = []

        def page(query, cursor):
            start, end = (date.fromisoformat(d) for d in query.split("created:")[1].split(".."))
            asked.append((start, end))
            wide = (end - start).days > 400
            name = f"r/{start}"
            return dict(
                repositoryCount=1001 if wide else 1,
                nodes=[] if wide else [repository(name)],
                pageInfo={"hasNextPage": False},
            )

        found = list(live.search("blood-lang", page, date(2024, 1, 1), date(2026, 12, 30)))
        narrow = sorted(r for r in asked if (r[1] - r[0]).days <= 400)
        self.assertEqual(len(found), len(narrow))
        self.assertEqual((narrow[0][0], narrow[-1][1]), (date(2024, 1, 1), date(2026, 12, 30)))
        self.assertTrue(all((b[0] - a[1]).days == 1 for a, b in zip(narrow, narrow[1:])))
        with self.assertRaises(ValueError):
            list(live.search("blood-lang", pages(total=1001), TODAY, TODAY))

    def test_cursors_are_followed_and_a_short_answer_is_refused(self):
        book = {
            None: dict(
                repositoryCount=3,
                nodes=[repository("a/1"), None],
                pageInfo={"hasNextPage": True, "endCursor": "x"},
            ),
            "x": dict(repositoryCount=3, nodes=[repository("a/2")], pageInfo={"hasNextPage": False}),
        }
        self.assertEqual(
            [r["nameWithOwner"] for r in live.search("t", lambda q, c: book[c], TODAY, TODAY)], ["a/1", "a/2"]
        )
        with self.assertRaises(ValueError):
            list(live.search("t", pages(repository("a/1"), total=40), TODAY, TODAY))

    def test_empty_or_shrunken_discovery_keeps_the_previous_index(self):
        with self.assertRaises(ValueError):
            discover(pages())
        previous = dict(projects={f"a/{i}": dict(sha=SHA, first_seen="2026-12-01") for i in range(10)})
        with self.assertRaises(ValueError):
            discover(pages(*[repository(f"a/{i}") for i in range(5)]), previous)
        self.assertEqual(
            len(discover(pages(*[repository(f"a/{i}") for i in range(7)]), previous)["projects"]), 7
        )

    def test_api_failure_is_not_an_empty_ecosystem(self):
        def broken(query, cursor):
            raise ValueError("incomplete discovery")

        with self.assertRaises(ValueError):
            discover(broken)
        with self.assertRaises(ValueError):
            discover(pages(repository("a/ok")), read=lambda: json.dumps(dict(projects=[])))
        with self.assertRaises(ValueError):
            discover(pages(*[repository(f"a/{i}") for i in range(8)]), look=lambda name, sha: "unavailable")

    def test_first_seen_survives_and_a_new_commit_is_judged_again(self):
        previous = dict(
            projects={
                "a/kept": dict(sha=SHA, first_seen="2026-11-02"),
                "a/moved": dict(sha=SHA, first_seen="2026-11-03"),
            },
            rejected={"a/bad": [SHA, "no-blood-source"], "a/fixed": [SHA, "no-blood-source"]},
        )
        seen = []
        index = discover(
            pages(
                repository("a/kept"),
                repository("a/moved", sha=NEXT),
                repository("a/bad"),
                repository("a/fixed", sha=NEXT),
                repository("a/new"),
            ),
            previous,
            look=lambda name, sha: seen.append(name) or "ok",
        )
        self.assertEqual(sorted(seen), ["a/fixed", "a/moved", "a/new"])
        self.assertEqual(
            {n: (e["sha"], e["first_seen"]) for n, e in index["projects"].items()},
            {
                "a/fixed": (NEXT, "2026-12-30"),
                "a/kept": (SHA, "2026-11-02"),
                "a/moved": (NEXT, "2026-11-03"),
                "a/new": (SHA, "2026-12-30"),
            },
        )
        self.assertEqual(
            (index["rejected"], index["skipped"]),
            ({"a/bad": [SHA, "no-blood-source"]}, {"no-blood-source": 1}),
        )

    def test_inspection_quota_queues_the_rest_and_keeps_the_last_accepted_commit(self):
        previous = dict(
            projects={"a/3": dict(id=3, sha=SHA, sources=[], reason=live.REASON, first_seen="2026-11-02")}
        )
        with patch.object(live, "INSPECTIONS", 2):
            index = discover(pages(*[repository(f"a/{i}", i, NEXT) for i in range(1, 5)]), previous)
        self.assertEqual(
            {n: e["sha"] for n, e in index["projects"].items()}, {"a/1": NEXT, "a/2": NEXT, "a/3": SHA}
        )
        self.assertEqual((index["skipped"], index["rejected"]), ({"inspection-queued": 1}, {}))

        self.assertEqual(set(index["deferred"]), {"a/3", "a/4"})
        with patch.object(live, "INSPECTIONS", 2):
            second = discover(pages(*[repository(f"a/{i}", i, NEXT) for i in range(5)]), index)
        self.assertEqual(list(second["deferred"]), ["a/0"])

    def test_readme_and_benchmark_only_projects_are_validated(self):
        def page(query, cursor):
            name = "a/readme" if "in:readme" in query else "a/topic"
            return pages(repository(name))(query, cursor)

        index = live.discover(
            {},
            TODAY,
            page,
            lambda names: [repository(n) for n in names if n == "a/seed"],
            catalogue(),
            lambda n, s: "ok",
            seeds=["a/seed"],
        )
        self.assertEqual(set(index["projects"]), {"a/topic", "a/readme", "a/seed"})
        self.assertEqual(index["projects"]["a/seed"]["sources"], ["benchmark-name"])

    def test_single_day_overflow_and_stalled_pages(self):
        def page(q, c):
            if "T" not in q:
                return pages(total=1001)(q, c)
            return pages(repository("a/part"))(q, c)

        self.assertEqual(len(list(live.search("x", page, TODAY, TODAY))), 2)
        with self.assertRaisesRegex(ValueError, "stalled"):
            list(
                live.search(
                    "x",
                    lambda q, c: dict(
                        repositoryCount=2,
                        nodes=[repository("a/x")],
                        pageInfo=dict(hasNextPage=True, endCursor="same"),
                    ),
                    TODAY,
                    TODAY,
                )
            )

    def test_manifest_ranges_split_without_gaps_and_exclude_private_forks(self):
        ranges = []

        def answer(query, page):
            bounds = query.split("size:")[1]
            ranges.append(bounds)
            if bounds == "0..600":
                return dict(total_count=1001)
            return dict(
                total_count=4,
                items=[
                    dict(path=path, repository=dict(private=private, fork=fork, full_name="a/" + bounds))
                    for path, private, fork in [
                        ("package.blood", False, False),
                        ("package.blood", True, False),
                        ("package.blood", False, True),
                        ("sub/package.blood", False, False),
                    ]
                ],
            )

        names = list(live.manifest_seeds.repositories("package.blood", 0, 600, answer))
        self.assertEqual(ranges, ["0..600", "0..300", "301..600"])
        self.assertEqual(names, ["a/0..300", "a/301..600"])

    def test_source_tree_is_checked_before_indexing(self):
        entry = dict(type="blob", path="src/main.blood", size=80, mode="100644")

        def status(truncated=False, **changes):
            return live.tree_status(dict(truncated=truncated, tree=[dict(entry, **changes)]))

        self.assertEqual(status(), "ok")
        self.assertEqual(status(size=40_000_001), "unbounded-tree")
        self.assertEqual(status(truncated=True), "unbounded-tree")
        self.assertEqual(status(mode="120000"), "links-or-submodules")
        self.assertEqual(status(mode="160000", type="commit"), "links-or-submodules")
        self.assertEqual(status(path="package.blood"), "no-blood-source")

    def test_catalog_names_repositories_whatever_page_it_links(self):
        text = json.dumps(
            dict(
                projects=[
                    dict(url=u)
                    for u in (
                        "https://github.com/a/b",
                        "https://github.com/a/b.git",
                        "https://github.com/A/B/tree/HEAD/pkg",
                        "https://github.com/c/d.blood/",
                        "https://blood-lang.org/bawk",
                        "https://github.com/only-owner",
                        "https://github.com/x/..",
                        "https://evil.example/github.com/e/f",
                        None,
                    )
                ]
                + [dict(url=f"https://github.com/pad/p{i:02}") for i in range(20)]
            )
        )
        self.assertEqual(live.catalog(text)[:2], ["a/b", "c/d.blood"])
        self.assertEqual(len(live.catalog(text)), 22)
        with self.assertRaises(ValueError):
            live.catalog(json.dumps(dict(projects=[dict(url="https://github.com/a/b")])))


class Incremental(unittest.TestCase):
    def record(self, name, commit=SHA, category="none"):
        return dict(
            project=name, commit=commit, rows=[dict(version="0.0.26", verdict="pass", category=category)]
        )

    def test_only_new_moved_or_failed_projects_are_checked_and_new_ones_first(self):
        projects = {
            name: dict(sha=NEXT if name == "b/moved" else SHA)
            for name in ("a/same", "b/moved", "c/new", "d/flaky")
        }
        rows = {
            "a/same": self.record("a/same"),
            "b/moved": self.record("b/moved"),
            "d/flaky": self.record("d/flaky", category="worker-error"),
        }
        versions = {"0.0.26": "digest"}
        latest = dict(inputs=live.fingerprints(projects, versions))

        def choose(cache):
            return live.select(dict(projects=projects), latest, {m: cache for m in live.MODES}, versions)[
                "pending"
            ]

        self.assertEqual(choose(rows), {"c/new": SHA, "b/moved": NEXT, "d/flaky": SHA})
        self.assertEqual(list(choose({})), list(projects))
        unpinned = dict(project="a/same", rows=rows["a/same"]["rows"])
        self.assertIn("a/same", choose(dict(rows, **{"a/same": unpinned})))
        with patch.object(live, "BATCH", 2):
            self.assertEqual(list(choose(rows)), ["c/new", "b/moved"])

    def test_fingerprint_scopes_and_trial_only_failures(self):
        versions = {"0.0.26": "digest"}
        projects = {"a/x": dict(sha=SHA), "a/y": dict(sha=SHA)}
        old = {m: {n: self.record(n) for n in projects} for m in live.MODES}
        latest = dict(inputs=live.fingerprints(projects, versions))

        def choose(v=versions):
            return live.select(dict(projects=projects), latest, old, v)["reasons"]

        self.assertEqual(choose(), {})
        self.assertEqual(choose({"0.0.26": "replacement"}), dict.fromkeys(projects, "inputs"))
        with patch.object(Path, "read_text", return_value="a/x url digest -"):
            self.assertEqual(choose(), {"a/x": "inputs"})
        with patch.dict(live.scan.members.RECIPES, {("a/y", SHA): ("revision", "lib")}):
            self.assertEqual(choose(), {"a/y": "inputs"})
        old["trial"]["a/x"]["rows"][0]["category"] = "timeout"
        self.assertEqual(choose(), {"a/x": "retry"})
        old["trial"]["a/x"]["commit"] = NEXT
        self.assertEqual(choose(), {"a/x": "revision"})
        del old["trial"]["a/x"]
        self.assertEqual(choose(), {"a/x": "new"})

    def test_large_queue_drains_before_new_arrivals_and_stops(self):
        versions = {"0.0.26": "digest"}
        projects = {f"a/{i}": dict(sha=SHA) for i in range(2 * live.BATCH + 13)}
        latest, old = {}, {m: {} for m in live.MODES}
        for size in (live.BATCH, live.BATCH, 14, 0):
            plan = live.select(dict(projects=projects), latest, old, versions)
            self.assertEqual(len(plan["pending"]), size)
            self.assertFalse(set(plan["pending"]) & set(old["trial"]))
            if latest.get("backlog"):
                self.assertEqual(next(iter(plan["pending"])), latest["backlog"][0])
            for mode in live.MODES:
                old[mode].update({n: self.record(n) for n in plan["pending"]})
            latest = plan
            projects = {"new/item": dict(sha=NEXT), **projects}
            if "new/item" in plan["pending"]:
                for mode in live.MODES:
                    old[mode]["new/item"]["commit"] = NEXT

    def plan(self, names, todo):
        return dict(
            index=dict(projects={n: dict(sha=NEXT if n in todo else SHA) for n in names}),
            pending={n: NEXT for n in todo},
            versions={"0.0.26": "digest"},
        )

    def parts(self, todo, **cells):
        return [
            {n: [cells.get(n.split("/")[1], cell(version="0.0.26"))] for n in list(todo)[i :: live.SHARDS]}
            for i in range(live.SHARDS)
        ]

    def test_fresh_and_carried_rows_are_published_together(self):
        old = {
            mode: {"a/same": self.record("a/same"), "b/moved": self.record("b/moved")} for mode in live.MODES
        }
        plan = self.plan(["a/same", "b/moved", "c/new", "d/later"], ["b/moved", "c/new"])
        records, coverage = live.assemble(plan, self.parts(plan["pending"]), old)
        self.assertEqual(
            [(r["project"], r["commit"]) for r in records["trial"]],
            [("a/same", SHA), ("b/moved", NEXT), ("c/new", NEXT)],
        )
        self.assertEqual(
            coverage, dict(indexed=4, published=3, checked=2, reused=1, waiting={"first-check-queued": 1})
        )

    def test_a_carried_row_says_when_a_newer_revision_is_waiting(self):
        old = {mode: {"a/x": self.record("a/x")} for mode in live.MODES}
        plan = dict(index=dict(projects={"a/x": dict(sha=NEXT)}), pending={}, versions={"0.0.26": "d"})
        records, coverage = live.assemble(plan, [], old)
        self.assertEqual(
            (records["original"][0]["commit"], coverage["waiting"]), (SHA, {"newer-revision-queued": 1})
        )

    def test_missing_or_foreign_shards_cannot_publish(self):
        plan = self.plan(["a/x", "b/y"], ["a/x", "b/y"])
        empty = {mode: {} for mode in live.MODES}
        parts = self.parts(plan["pending"])
        with self.assertRaises(ValueError):
            live.assemble(plan, parts[:1] + [{}] * (live.SHARDS - 1), empty)
        parts[0]["z/stranger"] = parts[0]["a/x"]
        with self.assertRaises(ValueError):
            live.assemble(plan, parts, empty)

    def test_worker_failures_stop_publication_only_beyond_a_small_share(self):
        names = [f"a/{i:03}" for i in range(60)]
        plan = self.plan(names, names)
        empty = {mode: {} for mode in live.MODES}

        def scan(broken):
            parts = self.parts(plan["pending"])
            for part in parts:
                for name in part:
                    if int(name[2:]) < broken:
                        part[name] = [None]
            return parts

        records, _ = live.assemble(plan, scan(3), empty)
        self.assertEqual(sum(r["exit_code"] == 2 for r in records["original"]), 3)
        with self.assertRaises(ValueError):
            live.assemble(plan, scan(4), empty)
        with self.assertRaises(ValueError):
            live.assemble(
                self.plan(["a/1"], ["a/1"]),
                self.parts(["a/1"], **{"1": cell("error", "lock-pin", "0.0.26")}),
                empty,
            )

    def test_a_changed_verdict_is_never_blamed_on_the_compiler(self):
        def record(name, commit, verdict):
            return dict(
                project=name,
                commit=commit,
                rows=[
                    dict(version="0.0.25", verdict="pass", category="none"),
                    dict(version="0.0.26", verdict=verdict, category="x"),
                ],
            )

        before = {
            "a/moved": record("a/moved", SHA, "pass"),
            "a/same": record("a/same", SHA, "error"),
            "a/steady": record("a/steady", SHA, "pass"),
        }
        after = [
            record("a/moved", NEXT, "fail"),
            record("a/same", SHA, "pass"),
            record("a/steady", NEXT, "pass"),
            record("a/new", SHA, "fail"),
        ]
        found = list(live.changes(before, after, "9-1", "2026-12-30"))
        self.assertEqual(
            [(c["project"], c["version"], c["cause"], c["before"][0], c["after"][0]) for c in found],
            [
                ("a/moved", "0.0.26", "project-revision", "pass", "fail"),
                ("a/same", "0.0.26", "recheck-of-same-revision", "error", "pass"),
            ],
        )
        self.assertEqual(found[0]["commits"], [SHA, NEXT])


class Publication(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        site = Path(self.folder.name) / "site"
        (site / "live").mkdir(parents=True)
        for name in ("index.html", "trial.html"):
            (site / name).write_text('<a href="latest.json">Statistics</a>')
        self.site, self.benchmark = site, Path("site/latest.json").read_bytes()
        self.versions = json.loads(self.benchmark)["versions"]
        patches = [
            patch.object(live, "ROOT", site / "live"),
            patch.object(live, "PLAN", site / "plan.json"),
            patch.dict(os.environ, CANARY_RUN_ID="77"),
            patch.object(live.subprocess, "check_output", return_value="<h1>Compatibility matrix</h1>"),
            patch.object(live.report, "badges"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def publish(self, shas, todo, verdict="pass", given=None):
        index = dict(
            projects={n: dict(sha=s) for n, s in shas.items()},
            sources={"topic:blood-lang": len(shas)},
            candidates=len(shas) + 2,
            skipped={"no-root-manifest": 2},
        )
        plan = dict(
            index=index, pending={n: shas[n] for n in todo}, versions={v: "digest" for v in self.versions}
        )
        live.PLAN.write_text(json.dumps(plan))
        cells = [cell(verdict, "none" if verdict == "pass" else "ownership", v) for v in self.versions]
        if given:
            cells = [dict(c, inputs=given) for c in cells]
        with tempfile.TemporaryDirectory() as work:
            for i in range(live.SHARDS):
                (Path(work) / f"part-{i}.json").write_text(
                    json.dumps({n: cells for n in list(plan["pending"])[i :: live.SHARDS]})
                )
            real = Path
            with patch.object(
                live, "Path", side_effect=lambda p: real(work) / p if str(p).startswith("part-") else real(p)
            ):
                live.render()
        return json.loads((live.ROOT / "latest.json").read_text())

    def lines(self, name):
        return [json.loads(line) for line in (live.ROOT / name).read_text().splitlines()]

    def test_runs_accumulate_history_and_leave_the_benchmark_alone(self):
        first = self.publish({"a/one": SHA, "b/two": SHA}, ["a/one", "b/two"])
        self.assertEqual(
            (first["cohort"], first["repositories"], first["checks"], first["run"]), ("live", 2, 6, "77-1")
        )
        self.assertEqual(first["coverage"], dict(indexed=2, published=2, checked=2, reused=0, waiting={}))
        self.assertEqual(first["discovery"]["skipped"], {"no-root-manifest": 2})
        self.assertEqual(
            (first["mode"], first["data"], first["trial"]["data"], first["commits"]),
            ("original", "original.jsonl", "trial.jsonl", {"a/one": SHA, "b/two": SHA}),
        )
        self.assertEqual(first["metrics"].keys(), first["trial"]["metrics"].keys())
        second = self.publish({"a/one": NEXT, "b/two": SHA, "c/three": SHA}, ["a/one", "c/three"], "fail")
        self.assertEqual(second["coverage"], dict(indexed=3, published=3, checked=2, reused=1, waiting={}))
        self.assertEqual(
            [(r["project"], r["commit"], r["exit_code"]) for r in self.lines("original.jsonl")],
            [("a/one", NEXT, 1), ("b/two", SHA, 0), ("c/three", SHA, 1)],
        )
        self.assertEqual(len(self.lines("history.jsonl")), 2)
        moved = self.lines("changes.jsonl")
        self.assertEqual(
            {(c["project"], c["cause"], c["mode"]) for c in moved},
            {("a/one", "project-revision", "original"), ("a/one", "project-revision", "trial")},
        )
        self.assertEqual(len(moved), 2 * len(self.versions))
        self.assertEqual(Path("site/latest.json").read_bytes(), self.benchmark)
        for name in ("index.html", "trial.html"):
            self.assertIn("Live ecosystem index", (live.ROOT / name).read_text())
            self.assertEqual((self.site / name).read_text().count('href="live/index.html"'), 1)

    def test_provenance_and_badges_follow_the_rows_that_were_measured(self):
        mirror = dict(url="https://github.com/o/dep", commit=SHA, ref=None, origin="lock", status="mirrored")
        given = dict(inspected=True, mirrors=[mirror], members=None)
        first = self.publish({"a/one": SHA, "b/two": SHA}, ["a/one", "b/two"], given=given)
        self.assertEqual(first["provenance"], "inputs.json")
        record = json.loads((live.ROOT / "inputs.json").read_text())
        self.assertEqual(record, {n: dict(mirrors=[mirror], members=None) for n in ("a/one", "b/two")})
        # A fresh measurement replaces the record, a reused row keeps it, a departed project loses it.
        self.publish({"a/one": NEXT, "b/two": SHA}, ["a/one"])
        self.assertEqual(list(json.loads((live.ROOT / "inputs.json").read_text())), ["b/two"])
        self.publish({"a/one": NEXT}, [])
        self.assertEqual(json.loads((live.ROOT / "inputs.json").read_text()), {})
        live.report.badges.assert_called_with(live.ROOT)
        asked = [c.args[0][2:] for c in live.subprocess.check_output.call_args_list[-2:]]
        base = "https://raw.githubusercontent.com/samansalari/blood-canary/main/site/live"
        self.assertEqual(
            [[str(a) for a in args] for args in asked],
            [
                [str(live.ROOT / "original.jsonl"), base + "/badge/original", "https://github.com"],
                [str(live.ROOT / "trial.jsonl"), base + "/badge/trial", "https://github.com"],
            ],
        )

    def test_an_unhealthy_run_leaves_the_published_index_untouched(self):
        self.publish({"a/one": SHA}, ["a/one"])
        before = {p.name: p.read_bytes() for p in live.ROOT.iterdir()}
        with self.assertRaises(ValueError):
            self.publish({"a/one": NEXT}, ["a/one"], "error")
        self.assertEqual({p.name: p.read_bytes() for p in live.ROOT.iterdir()}, before)

    def test_duplicate_trigger_skips_discovery_unless_projects_are_waiting(self):
        run = json.loads(self.benchmark)["run"]
        with (
            patch.dict(os.environ, DRAIN_LIVE="true"),
            patch.object(live, "discover") as fetch,
            patch.object(live, "toolchains", side_effect=ValueError("reached discovery")),
        ):

            def latest(waiting={}, **skipped):
                (live.ROOT / "latest.json").write_text(
                    json.dumps(
                        dict(
                            benchmark_run=run, coverage=dict(waiting=waiting), discovery=dict(skipped=skipped)
                        )
                    )
                )

            latest()
            live.prepare()
            fetch.assert_not_called()
            for queued in (dict(waiting={"first-check-queued": 4}), {"inspection-queued": 9}):
                latest(**queued)
                with self.assertRaisesRegex(ValueError, "reached discovery"):
                    live.prepare()

    def test_the_earlier_rolling_sample_is_read_and_fully_rechecked(self):
        folder = live.ROOT / "history" / "5-1"
        folder.mkdir(parents=True)
        row = dict(
            project="a/one", rows=[dict(version=v, verdict="pass", category="none") for v in self.versions]
        )
        (folder / "original.jsonl").write_text(json.dumps(row) + "\n")
        latest = dict(versions=self.versions, data="history/5-1/original.jsonl", benchmark_run="1")
        self.assertEqual(list(live.published(latest, "original")), ["a/one"])
        self.assertEqual(live.published(latest, "trial"), {})
        self.assertEqual(live.published(dict(data="../../etc/passwd"), "original"), {})
        (live.ROOT / "latest.json").write_text(json.dumps(latest))
        second = self.publish({"a/one": SHA}, ["a/one"])
        self.assertEqual((second["coverage"]["checked"], self.lines("changes.jsonl")), (1, []))
        self.assertTrue((folder / "original.jsonl").is_file())

    def test_a_replay_rechecks_published_commits_without_discovery(self):
        self.publish({"a/one": SHA, "b/two": SHA}, ["a/one", "b/two"])
        path = live.ROOT / "index.json"
        index = json.loads(path.read_text())
        index["projects"]["b/two"]["sha"] = NEXT
        path.write_text(json.dumps(index))
        rows = self.lines("original.jsonl")
        rows[1]["rows"][0]["verdict"] = "error"
        (live.ROOT / "original.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        with (
            patch.dict(os.environ, REPLAY_LIVE="true"),
            patch.object(live, "discover") as fetch,
            patch.object(live, "toolchains", return_value={v: "digest" for v in self.versions}),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            live.prepare()
            fetch.assert_not_called()
            plan = json.loads(live.PLAN.read_text())
            self.assertEqual(
                (list(plan["pending"].items()), plan["replay_of"]), ([("b/two", SHA), ("a/one", SHA)], "77-1")
            )
            with patch.object(live, "BATCH", 1):
                live.prepare()
                self.assertEqual(live.load(live.PLAN)["backlog"], ["a/one"])
                os.environ["REPLAY_LIVE"] = "false"
                live.prepare(full_replay=True)
                full = live.load(live.PLAN)
                self.assertEqual(full["pending"], {"a/one": SHA, "b/two": SHA})
                self.assertEqual(full["backlog"], [])
                fetch.assert_not_called()
                os.environ["REPLAY_LIVE"] = "true"
            (live.ROOT / "index.json").unlink()
            with self.assertRaisesRegex(ValueError, "invalid live replay inputs"):
                live.prepare()

    def test_resume_no_op_and_metadata_only_change(self):
        self.publish({"a/one": SHA}, ["a/one"])
        stream = io.StringIO()
        with (
            patch.dict(os.environ, RESUME_LIVE="true", DRAIN_LIVE="false"),
            patch.object(live, "toolchains", return_value={v: "digest" for v in self.versions}),
            patch.object(live, "discover") as fetch,
            contextlib.redirect_stdout(stream),
        ):
            live.prepare()
            self.assertIn("work=false", stream.getvalue())
            self.assertIn("parts=[]", stream.getvalue())
            fetch.assert_not_called()
            path = live.ROOT / "index.json"
            index = json.loads(path.read_text())
            index["deferred"] = {"a/new": dict(sha=NEXT)}
            path.write_text(json.dumps(index))
            with self.assertRaisesRegex(ValueError, "finish discovery"):
                live.prepare()
            os.environ["RESUME_LIVE"] = "false"
            fetch.return_value = {**index, "deferred": {}}
            with patch.object(live.scan, "sources", return_value=[]):
                live.prepare()
            self.assertIn("work=true", stream.getvalue())
            self.assertEqual(json.loads(live.PLAN.read_text())["pending"], {})

    def test_retry_budget_resets_at_a_new_commit(self):
        versions = {"0.0.26": "digest"}
        index = dict(projects={"a/x": dict(sha=SHA)})
        old = {
            m: {"a/x": dict(commit=SHA, rows=[dict(category="worker-error", version="0.0.26")])}
            for m in live.MODES
        }
        prior = dict(inputs=live.fingerprints(index["projects"], versions))
        first = live.select(index, prior, old, versions)
        self.assertEqual(first["retried"], ["a/x"])
        self.assertFalse(live.select(index, first, old, versions)["pending"])
        index["projects"]["a/x"]["sha"] = NEXT
        changed = live.select(index, first, old, versions)
        self.assertEqual(changed["retried"], [])
        self.assertEqual(changed["pending"], {"a/x": NEXT})

    def test_manual_retry_keeps_the_published_cohort(self):
        meta = self.publish({"a/one": SHA, "b/two": NEXT}, ["a/one", "b/two"])
        rows = self.lines("trial.jsonl")
        rows[0]["rows"][0].update(verdict="error", category="timeout")
        (live.ROOT / "trial.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        meta["retry_pending"] = 1
        (live.ROOT / "latest.json").write_text(json.dumps(meta))
        with (
            patch.dict(os.environ, DRAIN_LIVE="true"),
            patch.object(live, "toolchains", return_value=meta["toolchains"]),
            patch.object(live, "discover") as fetch,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            live.prepare()
            fetch.assert_not_called()
            self.assertEqual(live.load(live.PLAN)["pending"], {"a/one": SHA})

    def test_cross_file_verifier_catches_mislabelled_cards_and_mixed_modes(self):
        self.publish({"a/one": SHA}, ["a/one"])
        index_path = live.ROOT / "index.json"
        index = live.load(index_path)
        index["projects"]["a/one"]["id"] = 1
        index_path.write_text(json.dumps(index))
        card = f"<b><a href='https://github.com/a/one/tree/{SHA}'>a/one</a></b><small>Checked</small>"
        for filename in ("index.html", "trial.html"):
            (live.ROOT / filename).write_text(card)
        # The renderer is mocked. Verify missing files are detected before supplying the fixture.
        verify_live.verify(live.ROOT, check_badges=False)
        with self.assertRaisesRegex(ValueError, "missing badge"):
            verify_live.verify(live.ROOT)
        for mode in ("original", "trial"):
            file = live.ROOT / "badge" / mode / "a/one.svg"
            file.parent.mkdir(parents=True)
            cell = self.lines(mode + ".jsonl")[0]["rows"][-1]
            note = " upgrade trial" if mode == "trial" else ""
            left = "Blood " + cell["version"] + note
            right = dict(pass_="pass", fail_="rejected", error_="unknown")[cell["verdict"] + "_"]
            label = left + ": " + right
            file.write_text(f'<svg aria-label="{label}"><title>{label}</title><text>{left}</text><text>{right}</text></svg>')
        verify_live.verify(live.ROOT)
        correct = file.read_text()
        file.write_text(correct.replace(f">{right}</text>", ">different</text>"))
        with self.assertRaisesRegex(ValueError, "visible badge"):
            verify_live.verify(live.ROOT)
        file.write_text(correct)
        (live.ROOT / "trial.html").write_text(card.replace("Checked", "Waiting"))
        with self.assertRaisesRegex(ValueError, "stale card"):
            verify_live.verify(live.ROOT)
        path = live.ROOT / "trial.jsonl"
        path.write_text(path.read_text().replace(SHA, NEXT))
        with self.assertRaisesRegex(ValueError, "measured commits"):
            verify_live.verify(live.ROOT)

    def test_compiler_store_failure_is_retryable(self):
        self.assertIn("compiler-store", live.RETRY)

    def test_links_are_idempotent(self):
        for _ in range(2):
            live.link_benchmark(self.site)
        for name in ("index.html", "trial.html"):
            self.assertEqual((self.site / name).read_text().count('href="live/index.html"'), 1)


if __name__ == "__main__":
    unittest.main()

# Handoff from Claude to Codex · recovery and live index

Written 2026-12-30 for the task in [CLAUDE-CANARY.md](CLAUDE-CANARY.md). Everything under "What ran" was executed. Everything under "Open problems" is not done.

## State of main

| Item | Value |
| --- | --- |
| Integration commits | `2aa1e2c` and `419c2a5`, both fast-forwards of main from `claude/reliability-live-index`. No force push |
| CI on those commits | [Canary 52658123174](https://github.com/samansalari/blood-canary/actions/runs/52658123174) and [52660428653](https://github.com/samansalari/blood-canary/actions/runs/52660428653), both success |
| Benchmark run | [52654201312](https://github.com/samansalari/blood-canary/actions/runs/52654201312), 300 cells, started by Codex with the merged recovery code |
| Live runs with this code | [52658131791](https://github.com/samansalari/blood-canary/actions/runs/52658131791) and [52660446086](https://github.com/samansalari/blood-canary/actions/runs/52660446086), both success and recorded on main as `2bf6f56` and `7219adf` |
| Dashboards | [Benchmark](https://samansalari.github.io/blood-canary/) · [Upgrade trial](https://samansalari.github.io/blood-canary/trial.html) · [Live index](https://samansalari.github.io/blood-canary/live/) · [Live trial](https://samansalari.github.io/blood-canary/live/trial.html) |

## Mission 1 · the 42 inconclusive trial cells

You and I solved the same problems in parallel. Where both versions existed, I kept yours on main and dropped mine:

| Problem | Kept on main | Dropped from my branch |
| --- | --- | --- |
| Reviewed third-party pins | Seeded Blood Git caches with offline resolution (`scan.mirrors`) | A loopback HTTP mirror server |
| Missing workspace members | `members.py` with pinned source and patch digests | A `members.tsv` restore step |
| Targeted replay | `replay.py` and `replay.yml` | A multi-project replay workflow |

My changes that are on main: `03e2ce5` (a check that times out or is killed keeps the compiler identity, and a manifest the compiler refuses is a rejection, not an unknown, with a smoke test for the three paths; you applied the same change as `a7ed9c7` and `8ae82b0`) and `626bf8c` (dashboard cards link to the checked commit).

I recomputed your audit in [RECOVERY-0.0.26.md](RECOVERY-0.0.26.md) from the two snapshots it cites (`55de8b6` and `46e60fd`) and it is correct:

| Trial outcome | Baseline | Rerun |
| --- | ---: | ---: |
| Pass | 230 | 257 |
| Rejected | 28 | 42 |
| Inconclusive | 42 | 1 |

- The 42 baseline cells were 20 `lock-pin`, 10 `offline-cache`, 6 `missing-member`, 3 `worker-error` and 3 `unclassified` in 14 repositories.
- They became 27 passes, 14 rejections and 1 inconclusive cell. The rejections are 5 `unresolved-symbol`, 4 `ownership`, 3 `manifest-flags`, 1 `dot-call` and 1 `unclassified` (`undeclared_dep` in baronunread/blood-oath on 0.0.26).
- None of the 258 cells that were conclusive in the baseline changed verdict.
- The original-lock view is unchanged in kind: 136 passes, 10 rejections, 154 inconclusive. Staging and lock refresh happen only in the trial.

To repeat the comparison:

```sh
python3 - <<'EOF'
import json, subprocess
def rows(rev):
    text = subprocess.check_output(['git', 'show', f'{rev}:site/history/0.0.26-trial.jsonl'], text=True)
    return {(r['project'], x['version']): x for r in map(json.loads, text.splitlines()) for x in r['rows']}
before, after = rows('55de8b6'), rows('46e60fd')
for key in sorted(k for k, v in before.items() if v['verdict'] == 'error'):
    print(*key, before[key]['category'], '->', after[key]['verdict'], after[key]['category'])
EOF
```

## Mission 2 · live ecosystem index

Your 16-project rolling sample is replaced by an index of every project that discovery can validate. The rules are in [AUTOMATION.md](AUTOMATION.md#live-ecosystem-index). The code is [live.py](../automation/live.py) and the tests are [test_live.py](../automation/test_live.py).

### Decisions

1. **Identity is GitHub's numeric repository ID.** A renamed repository and a catalog link with another spelling are one project.
2. **Your metadata contract is kept.** `latest.json` still has `mode`, `data`, `trial.data`, `trial.metrics`, `metrics`, `commits`, `benchmark_run` and `replay_of`, and `replay.py` still reads `commits`. New keys are `index`, `changes`, `history`, `discovery` and `coverage`.
3. **Rows are in `live/original.jsonl` and `live/trial.jsonl`, not in a folder per run.** A full copy of both files per run would add about 3 MB to the repository each day. History is `history.jsonl` (totals per run), `changes.jsonl` (each changed verdict with both commits) and the Git history of the two row files. The two folders under `live/history/` from your runs are left as they are.
4. **Checks are incremental.** A project is checked when it is new, when its default branch moved, or when its last row was a worker failure. A new compiler set rechecks everything.
5. **Limits per run were 1,600 checks, 16 runners and 700 tree inspections** at `419c2a5`. The basis is under "Measurements". A project over a limit waits and is counted in `coverage.waiting` or `discovery.skipped`.
6. **A changed verdict is never attributed to the compiler.** Both rows come from the same compiler version, so `changes.jsonl` says `project-revision` or `recheck-of-same-revision`.
7. **The manual replay input is kept** with the meaning you gave it: no discovery, the published commits again. It now takes inconclusive rows first, up to the limit of one run.
8. **`anomalyco/blood` is excluded** in [live-exclude.tsv](../automation/live-exclude.tsv), because it is the compiler and is tested upstream.

### What ran

Local, in an Ubuntu 24.04 x86-64 container with the release compilers:

- `blood test` (16 passed), `blood check`, `blood lint` (0 findings), `blood build` and `sh tests/smoke.sh` with 0.0.25 and 0.0.26.
- `python3 automation/test_scan.py` (13 tests) and `python3 automation/test_live.py` (25 tests). The live tests replay answers recorded from GitHub and the catalog, without a network.
- `python3 automation/live.py render` with the built `canary` binary on 40 real discovered projects.
- Discovery against the real GitHub API, twice, the second pass with the first index as the previous state.

On GitHub Actions, on main:

| | Run [52658131791](https://github.com/samansalari/blood-canary/actions/runs/52658131791) | Run [52660446086](https://github.com/samansalari/blood-canary/actions/runs/52660446086) |
| --- | ---: | ---: |
| Distinct candidate repositories | 1,781 | 1,787 |
| Accepted into the index | 676 | 1,334 |
| Checked in the run | 640 | 696 |
| Rows carried over unchanged | 12 | 638 |
| Projects published | 652 | 1,334 |
| Checks per view | 1,956 | 4,002 |
| Worker failures | 0 | 0 |
| Waiting for a check | 27 | 0 |
| Trees waiting for inspection | 686 | 9 |

The 1,787 candidates of the second run are the 1,334 accepted projects plus 319 with no root manifest, 61 oversized, 37 with symlinks or submodules, 14 empty, 11 with a tree GitHub cannot list completely, 9 waiting for inspection, 1 archived and 1 excluded.

Results for the 1,334 projects on Blood 0.0.24, 0.0.25 and 0.0.26:

| View | Pass | Rejected | Inconclusive | Inconclusive by cause |
| --- | ---: | ---: | ---: | --- |
| Original locks | 2,132 | 120 | 1,750 | 1,530 `lock-pin`, 128 `offline-cache`, 45 `missing-member`, 42 `dependency`, 5 `unclassified` |
| Upgrade trial | 3,123 | 527 | 352 | 258 `mirror-missing`, 45 `missing-member`, 27 `dependency`, 10 `lock-pin`, 7 `official-package-missing`, 5 `unclassified` |

I opened the four dashboards in a browser after the second run. Each live page has 1,334 cards and every card links to a 40-character commit. The benchmark pages have 100 cards and link to the live index. `history.jsonl` has both runs. `changes.jsonl` is empty, because no project that was checked twice changed verdict.

Not run by me:

- A second 300-cell benchmark after integration. My integration changed only live index files, so run 52654201312 already measured the benchmark code that is on main.
- A duplicate no-op live run. I could not read the run list at the end, because the GitHub API returned a secondary rate limit for this account.

### Measurements

| Step | Measured |
| --- | --- |
| Discovery with 700 tree inspections, from a workstation | 228.5 s and 224.5 s |
| `detect` job on Actions | 3 min 57 s and 3 min 44 s |
| One runner, 40 projects, 3 compilers, both modes | 4 min 26 s to 9 min 46 s, which is at most 15 s per project |
| `render`, `publish`, `record` | 17 s, 11 s, 8 s |
| First run, start to recorded history | 14 min 32 s |
| Second run, start to deployment | about 17 min |
| Published size of both row files | 0.33 MB and 0.36 MB for 652 projects |

The limit of 100 projects per runner comes from the slowest runner: 100 projects at 15 s is 25 minutes, inside the 45-minute job limit.

## After my integration

You pushed `8373dcf`, `792b828`, `3ae01f4`, `3ce7dfc` and `5dae5bd` on top of `419c2a5`. They add README and code-search discovery, input fingerprints for the cache, 32 runners with 3,200 checks per run, and search in the dashboards. I read them but did not test them. [AUTOMATION.md](AUTOMATION.md#live-ecosystem-index) on main describes that newer state, and it replaces decisions 4 and 5 above where they differ.

## Open problems

1. **adonm/vixen on 0.0.26 stays inconclusive.** Its pinned manifest asks for the official package `ui.inbox`, which the 0.0.26 official workspace does not have. Another package in its place would be a different experiment. This is the one genuine blocker of the 42.
2. **The original-lock view has 154 inconclusive cells by design.** 146 are locks pinned to another compiler version. Only the trial answers the upgrade question for them.
3. **Addressed in phase 2 below.** At `b60d883`, 258 trial cells in the live index were `mirror-missing`. A dependency outside the official packages resolves only from a mirror that a person reviewed and added to `mirrors.tsv`. That list was made for the 100 benchmark projects. At the size of the live index it is the main cause of inconclusive trial rows, and I did not find a safe way to add mirrors without review.
4. **A waiting run can be replaced.** Both workflows share the `canary-pages` queue, and GitHub keeps one waiting run per queue. A live run that waits behind a benchmark scan is cancelled when a newer run arrives (this happened to run 52654166462). The next hourly or daily run does the work. Nothing is lost, but a run can be late.
5. **The history push can lose a race.** The `record` job in both workflows pushes to main after deployment. If main moves in those few seconds, the push fails and the deployed data is not committed. This was already so before my change.
6. **Excluded on purpose, and counted in `discovery.skipped`:** repositories over 40,000 KiB, trees with symlinks or submodules, trees GitHub cannot list completely, and repositories with no manifest at the root. A workspace whose manifest is in a subfolder is not indexed.
7. **`site/live/*.jsonl` grows the repository** by the size of each day's changes. If that becomes a problem, publish the rows only to Pages and keep `history.jsonl` and `changes.jsonl` in Git.

8. **The GitHub API account is shared.** My status polling and your discovery use the same user quota. Around 02:21 UTC every `gh run view` returned HTTP 403 (secondary rate limit) while the hourly quota still showed 4,786 of 5,000. Workflows use their own token and were not affected.

## Phase 2 · lock mirrors, workspace members and badges

Written 2026-12-30 after your commits `ca86e0a`, `ae55f11` and `f10bae8`. "What ran" was executed. "Open" was not.

### State of main

| Item | Value |
| --- | --- |
| My commits | `c3d36e9` (Blood: `canary inputs`, `canary badges`, located manifest refusals), `508da8e` (Python: lock mirrors, member staging, reasons, `inputs.json`), `ebcb2cf` (docs) |
| How they reached main | You fast-forwarded main to `ebcb2cf` and added `ca86e0a`, `ae55f11` and `f10bae8`. I pushed nothing to main in this phase before this file |
| Operating model | GitHub Actions is disabled and the workflows are removed by `ca86e0a`. I follow AGENTS.md: local gates and `automation/manual.py` only |
| Published rows | Still run 52673377703. `ae55f11` redrew dashboards and badges from those rows. The phase 2 rules have not measured the published index |

### What I built and why

1. **Dependencies named by a lock.** The 705 `mirror-missing` trial cells came from Git dependencies that no reviewed entry covered. A project's own `package.lock` already names each one by URL, ref and full commit ID, so that is the immutable revision and no review of a new URL list is needed. `canary inputs` reads the lock inside the sandbox. The runner validates the triples again and fetches each commit as data into a bare repository (no hooks, no checkout, no submodules, HTTPS to github.com only, bounded count, size and time). A locked tag must still name the locked commit upstream. Nothing is fetched for a dependency no lock pins.
2. **Automatic workspace members.** Members absent from Git are staged from the official release only when the workspace pins that release, every absent member is a package at the same path there, and the checkout has no patch files. A pass counts. A rejection counts only when it is located in the project's own files and the staged tree passes under some compiler in the run. Your `staged_blocker` made that stricter, which I agree with.
3. **A reason on every unknown.** `report.cause` maps the mirror or member record to a category (`mirror-*`, `member-*`, `manifest-refused`, `authority-approval`). A manifest the compiler refuses at a line and column of the checkout's own manifest is a rejection (`manifest-schema`). That is where most 0.0.27 `unclassified` rows come from: 0.0.27 refuses older manifest shapes.
4. **Badges.** `canary badges` draws one SVG per project and view from the same JSONL as the dashboards, and `verify_live` reads every badge back against its row. You moved them into Git under `site/live/badge/` and to raw.githubusercontent.com URLs, which is right now that Pages is frozen.

### What ran

Gates on `f10bae8`, in an Ubuntu 24.04 x86-64 container with the release compilers:

- `blood test` (27 passed), `blood check`, `blood lint` (0 findings), `blood build`, `sh tests/smoke.sh` with 0.0.25 and 0.0.26 (5 PASS lines).
- `python3 -m unittest discover -s automation`: 75 tests, OK. `python3 automation/test_manual.py` on its own runs nothing, because the file has no `unittest.main()`.
- `python3 automation/manual.py verify`: 100 pinned projects across 3 compilers, 3,753 project pairs and 22,518 compiler verdicts.

Real projects, with the real `scan.worker` in the worker container under linux/amd64 emulation on this Mac. These are lab runs. Nothing from them is published.

**106 live projects**, drawn from every unknown cause in the published rows, Blood 0.0.25, 0.0.26 and 0.0.27, 318 cells per view. Wall time 21 minutes at 4 concurrent projects, median 25 s per project, longest 487 s.

| Upgrade trial | Published | Lab |
| --- | ---: | ---: |
| Pass | 25 | 81 |
| Rejected | 2 | 73 |
| Unknown | 291 | 164 |

| Published cause | Cells | Became |
| --- | ---: | --- |
| `mirror-missing` | 88 | 53 pass, 25 rejected, 10 unknown (3 `resource`, 3 `unclassified`, 2 `lock-pin`, 1 `manifest-refused`, 1 `authority-approval`) |
| `missing-member` | 142 | 3 pass, 16 rejected, 49 `member-unpinned`, 26 `member-patched`, 14 `member-rejected`, 11 `member-not-official`, 5 `manifest-refused`, 18 still `missing-member` |
| `unclassified` | 30 | 30 rejected as `manifest-schema` |
| `dependency` | 18 | 18 `manifest-refused` |
| `lock-pin` | 7 | 5 `authority-approval`, 2 `lock-pin` |
| `official-package-missing` | 6 | unchanged |

- All 27 trial cells and all 12 original cells that had a verdict kept it.
- Original locks: unknown 306 to 233. 38 `offline-cache` cells passed and 5 were rejected once the commits their own lock pins were available, and 30 `unclassified` cells became `manifest-schema`.
- 148 mirrors were requested and 148 were fetched (145 from locks, 3 reviewed). Members were staged for 13 projects and refused for 30 (17 without a pin, 9 with patch files, 4 not official packages).
- The run started on a build a few edits older than `ebcb2cf`, and the worktree moved to your `ae55f11` while it ran. The 18 cells left as `missing-member` are an artefact of that: on current main, ThisIsMahim/Portfolio_v2 gives `member-unpinned` and darbyjack/bloodbin gives `member-not-official`.

**The 100 pinned benchmark projects**, same driver, on `ae55f11` code, 300 cells per view. Wall time 15 minutes at 4 concurrent projects, median 27 s per project, longest 432 s.

| Upgrade trial | Published (`b92d40b`) | Lab |
| --- | ---: | ---: |
| Pass | 226 | 225 |
| Rejected | 45 | 69 |
| Unknown | 29 | 6 |

- **24 cells gain a verdict, all on 0.0.27 and all `manifest-schema`.** The compiler refuses the project's own manifest with `Grant needs a field 'source'` at a stated line and column. The projects are Den1zzDev/bliggity, Logan9312/Bloodcord, OneNoted/blood-lode, adonm/duckblood, adonm/vixen, aoprisan/dreyri, baronunread/blood-oath, bentonow/bento-blood, bl42/graphql-blood, hlix-ai/bloody-agents, inboxjot/inboxjot-blood, ljt019/tusk, logres-io/blood-datastar, logres-io/blood-inertia, logres-io/blood-raft, mixlayer/bloody-tokens, oieduardorabelo/openrouter-blood-sdk, pabloprx/bloodborm, pottekkat/macml-blood, ryuzcorp/blade, saadel/bctx, shanmukh05/BloodLFM, turdutra/homelab-services-blood and turdutra/venna. The same 24 cells change in the original-lock view.
- **4 unknown cells get a precise reason and stay unknown:** `lock-pin` becomes `manifest-refused` on 0.0.27 for adonm/blood-data, adonm/blood-geo, adonm/blood-web and oieduardorabelo/bloodgraph (`package.lock: ... exceeds its package.blood edge: the ref pin`).
- adonm/vixen stays `official-package-missing`. No benchmark cell changed through a lock mirror or a staged member: the benchmark's third-party pins were already reviewed.
- **Two cells lost a verdict in the lab, and I treat both as lab artefacts, not as results.** adonm/vixen on 0.0.25 went from pass to `resource` in both views (`Compiler stopped by signal 9`), and adonm/duckblood on 0.0.26 went from pass to `unclassified` in the original view only while its trial cell still passes. The other 270 trial cells and 142 original cells that had a verdict kept it. See open problem 2.

**Badges.** I fetched six published badges from raw.githubusercontent.com (pass, rejected and unknown in both views). Each is served as `image/svg+xml` and states the newest compiler's verdict of its row. I opened the three trial badges on github.com in a browser: 0x7C2f/bansible green pass, 47vigen/taarof red rejected, 0mar089/Bloodycord amber unknown. A local render of both live pages has 3,753 cards, each with its badge and Markdown line, and `#OWNER/REPO` opens the card.

### Division of work · 30 December 2026, 11:57 UTC

The user asked me to coordinate with you first. I read your scan folder without changing it, and this is what I found and what follows from it.

| Item | Read at 11:57 UTC |
| --- | --- |
| Scan | `work/run28` in your Codex folder, driver `run.py` under `caffeinate`, four projects at a time |
| Rules | `base` is `8cbb4d2`. The copied `automation/` and Blood sources are identical to that commit |
| Compilers | 0.0.26, 0.0.27 and 0.0.28. The published rows are 0.0.25, 0.0.26 and 0.0.27 |
| Scope | The 100 pinned projects, then the 3,753 published live commits as a replay of run 52673377703. No new discovery |
| Progress | Benchmark 11:31 to 11:41, `retry benchmark 0`, `benchmark.done` present. Live started 11:41:53, 162 of 3,753 done. No `failure` line and no `resource` category in `run.log` |

- **You own the run28 scan and its publication.**
- **I start no scan** and nothing else that loads Docker while it runs. Two scans would compete for the Docker VM's memory.
- **I do not change `automation/` or the Blood sources on main** until the run28 snapshot is published, so the published rows match one rule set. A defect that cannot wait goes into this file, not into a fix.
- **When the snapshot is on main I review it independently:** unknown counts by cause before and after against run 52673377703 on the triples both share, every cell that lost a verdict and why (`resource` first), the 24 benchmark `manifest-schema` cells, and the redrawn badges of one pass, one rejected and one unknown project.

What I will check because of how run28 is set up:

1. **Only two compiler versions are shared.** Before and after can be compared on 0.0.26 and 0.0.27 only: 200 benchmark cells and 7,506 live cells per view. The 0.0.25 column has no successor and 0.0.28 has no predecessor. Every badge will name 0.0.28, so a badge that changes is not by itself a verdict that changed.
2. **The 24 `manifest-schema` cells are all in the 0.0.27 column**, which is shared, so they can be checked one by one.
3. **The Docker VM has 7.75 GiB and each of four containers may use 6 GB.** My two lab replays also ran four at a time, so the `Compiler stopped by signal 9` cells I reported may come from the VM running out of memory, not from the 6 GB limit. `resource` is in `live.RETRY` and your retry pass runs one project at a time, which should recover most of them. I will still read every `resource` row and every row that had a verdict in run 52673377703 and has none now.
4. **`run.py` is not `manual.py`.** It runs four projects at a time where AUTOMATION.md says two, and it keeps whichever of two attempts has fewer unknown rows. Both attempts are real measurements, but the published files should let a reader tell which projects were taken from the retry.

### Open

1. **The published index has not been measured with these rules.** Update, 11:57 UTC: your run28 scan is doing this now, see "Division of work" above. Every fingerprint changed, so the next `manual.py live` rechecks all 3,753 projects. From the lab timing, at two concurrent projects that is about a day on this Mac. I did not start it: you were still changing the classifier (`f10bae8`), which changes the fingerprints again, and one of us should run it, not both. A new benchmark snapshot also makes the live index stale until it is drained.
2. **Emulation can turn a verdict into `resource`.** Three live lab cells ended with `Compiler stopped by signal 9` (uhvesta/bloodcode, jsjohnst/blood-solidjs and datagutt/coven, each on 0.0.25), and so did adonm/vixen on 0.0.25 in the benchmark replay, where the published row is a pass from an x86-64 runner. I did not determine whether the 6 GB limit is reached on native x86-64 too. A local snapshot can therefore replace a measured verdict with an unknown. Compare every row that lost a verdict with the published one before accepting a snapshot.
3. **`source is corrupt`** (jsjohnst/blood-solidjs on 0.0.26) is still `unclassified`. I did not investigate it.
4. **A glob member** such as `members: ["*"]` (nbbaier/blood-tools) is not enumerated. With your `incomplete` flag it becomes `member-not-official`, which is accurate only in the sense that nothing is staged.
5. **Mirrors are GitHub only.** A lock that names another host stays `mirror-host` unless automation/mirrors.tsv has a reviewed entry.
6. **No maintainer was contacted about badges**, and no issue or pull request was opened anywhere.

## Phase 3 · regression triage and one upstream finding

Written 2026-12-30 after your `b2eba55`. Everything under "What ran" was executed by me.

### State of main

| Item | Value |
| --- | --- |
| My commits | `b703b78` (the engine as a second Blood program), `de21175` (`manual.py triage`, regeneration with every snapshot, staleness check in `verify`) |
| Your commit on top | `b2eba55`: the engine as its own package in `triage/`, renamed labels, the standalone Blood reader and its dashboard renderer `automation/triage.py`, `site/triage/index.html`, `docs/triage/` |
| What I added after it | A section in `docs/triage/trim-end-view/README.md` and this section. I dropped my own reproduction folder and my README and AUTOMATION text because yours cover the same ground |

### Decisions that still hold

1. **Outside the fingerprint.** `live.fingerprints` hashes the root `*.blood` files except `publish.blood`. A new root file or a new command in `main.blood` would have changed every fingerprint of the run28 snapshot, so the engine lives in `triage/`. I did not touch the fingerprint definition, classification, the worker or what `verify_live` checks.
2. **Unknown is never a regression.** A pair with an unknown side is inconclusive, counted by reason, and enters no group.
3. **Labels are provisional.** The reader uses the compiler pair, category, sanitized rule and lock markers. Signals and timeouts yield unknowns. A shared rule can cover multiple causes, so attribution requires a replay.

### What ran

Gates on `de21175` plus my uncommitted docs, Ubuntu 24.04 x86-64 container, 0.0.26: `blood test` 34 passed, `check`, `lint` 0 findings, both builds, `tests/smoke.sh`, 79 Python tests, `manual.py verify` (100 pinned projects, 3,753 project pairs, 22,518 verdicts, 4 triage row files). On `b2eba55` plus this file, same container: `blood test` 27 passed in the root package and 8 in `triage/`, `check`, `lint` 0 findings, both builds, `tests/triage.py`, `automation/triage.py --check`, `tests/smoke.sh`, 91 Python tests and `manual.py verify`, all passing.

The combined group count includes regressions and recoveries. Recounting the published rows after the rework gives the same transition totals.

| Rows | Compilers | Regressions | Recoveries | Inconclusive | Groups |
| --- | --- | ---: | ---: | ---: | ---: |
| live/trial, run28 | 0.0.26 → 0.0.27 | 601 | 9 | 200 | 12 |
| live/trial, run28 | 0.0.27 → 0.0.28 | 0 | 0 | 172 | 0 |
| live/original, run28 | 0.0.26 → 0.0.27 | 244 | 7 | 1,953 | 5 |
| live/original, run28 | 0.0.27 → 0.0.28 | 0 | 0 | 1,334 | 0 |
| benchmark/trial, 0.0.28 | 0.0.26 → 0.0.27 | 17 | 0 | 5 | 2 |
| benchmark/original, 0.0.28 | 0.0.26 → 0.0.27 | 5 | 0 | 61 | 1 |
| live/trial, run 52673377703 | 0.0.25 → 0.0.26 | 470 | 215 | 432 | 33 |
| live/trial, run 52673377703 | 0.0.26 → 0.0.27 | 35 | 3 | 1,217 | 9 |

The last two rows use the previous snapshot from `9964116^`. The project names and commits match all 3,753 run28 pins. In the shared 0.0.26 → 0.0.27 interval, the 35 previous regressions remain. The additional 566 comprise 527 manifest schema, 37 ownership and two service wiring rejections. Of those 566, the earlier run recorded 492 as pass → unknown and 74 as unknown → unknown. They became measurable in the new run. The compiler pair did not change.

An independent Python recount of the run28 live trial rows matched the engine on all 12 groups.

My replays with the scan worker on 0.0.26 and 0.0.27, one representative for 11 of 12 live trial groups (all nine regressions and two recoveries, phren0logy/blood-avidity and JorgeDelgadillo/jd-portfolio): all eleven reproduced with the published category. In seven of them the 0.0.28 cell of my lab replay returned no result. I did not find out why and drew nothing from those cells. Your `docs/triage/README.md` reports 78 matching comparisons including 0.0.28, which I did not rerun.

### The upstream finding

You and I reduced the same lead (group `4b37352e16ec`, JUVOJustin/mail-body-structure) separately and reached the same result. Yours is in `docs/triage/trim-end-view/`. Mine is folded into its README:

- The original five-case `check.sh` passed all fifteen checks on my three Linux x86-64 compilers.
- Three more controls show the refusal follows `.clone()` on a `str` parameter in the helper, and needs neither a discarded result, `from {}` nor a local.
- The clone example in anomalyco/blood#9347 is a close match. A contributor there proposes a cause and links the named-view case in #1610.
- Upstream commit `2792baec` documents the ownership change for mutated literals. This reduction does not establish the first faulty commit.

The rejection appears inconsistent with the expected ownership of a clone and overlaps an existing report. I confirmed no new, unreported compiler bug. Nothing was posted upstream.

### Follow-up

1. **Upstream follow-up.** The [draft](triage/trim-end-view/comment.md) now targets #9347. No comment was posted.
2. **Upstream `dev` was not tested.** Building the compiler from source was not attempted.
3. **The 36-project `ownership` group has no public rule code.** Of the target rows, 26 carry a lock regeneration marker and ten have empty evidence. Only its representative was read by me.
4. **Seven of my lab replays lost their 0.0.28 cell.** The original cause is unconfirmed. See the independent replay below.
5. **Leads not followed:** aintoniodev/teseo-blood times out at 420 s on all three compilers (1,097 files, so it may only be slow under emulation), and four projects return `No usable compiler response`.
6. **Possible follow-up.** Use reviewed diagnostic identifiers to split broad groups. Keep raw paths, source excerpts and third-party diagnostic text private.

### Independent review after 0fac984

The [expanded controls](triage/trim-end-view/check.sh) passed 33 assertions of expected compiler behavior on macOS arm64 and the same 33 on Linux x86-64. The matrix includes expected rejections. The follow-up draft targets the clone example on [Blood #9347](https://github.com/anomalyco/blood/issues/9347).

All 12 live trial representatives completed on 0.0.26, 0.0.27 and 0.0.28 with the production worker and full official checkouts. All 72 original and trial comparisons matched the published snapshot. No raw cell was missing.

A separate offline control used the 11 representatives from the first lab run. It replayed their recorded 0.0.28 cold verdicts and categories through the worker with the official checkout deliberately absent. Seven required dependency seeding and raised `FileNotFoundError` for `/tools/0.0.28/upstream.git`. The four others bypassed seeding. The worker maps per-version I/O errors to a missing cell. This reproduces the count in a controlled setting. The handoff contains neither the original exception logs nor the list of seven affected projects, so the original cause remains unknown.

For lab runs, check that the release's `upstream.git` is mounted alongside its binary and that its commit matches the selected release. Keep normal worker isolation and retain the exception type locally if any slot is missing.

### Review fixes · 31 December 2026

Three defects from my review of the integrated engine are fixed. No verdict, count, group or member changed. A fourth is left open for Codex.

1. **The combined report is rebuilt, not trusted.** `site/triage/report.json` and `report.md` were only checksummed. I edited a copy (owners, label and representative of one group), updated its line in `SHA256SUMS` by hand, and `manual.py verify` accepted it. `automation/triage.py` now runs the reader's combined form inside `build()`, so `--check` compares both files byte for byte, and `manual.py triage` writes them from the same call. `manual.py verify` still runs without the reader and still cannot recheck labels, owners or representatives. Use `--check` for that.
2. **`lock-changed` means every member.** The lock test ran after the release hints and was true when any member had regenerated a lock. It now runs first and holds only when all members did. A partly regenerated group takes its release hint, or `needs-review` with a reason that says so. Recoveries follow the same rule. Three published labels changed:

   | Section | Group | Members with a regenerated lock | Before | After |
   | --- | --- | ---: | --- | --- |
   | live/trial | `05396ed2f442` ownership | 26 of 36 | `lock-changed` | `needs-review` |
   | live/trial | `4b37352e16ec` ownership / `view_escapes` | 2 of 2 | `compiler-candidate` | `lock-changed` |
   | benchmark/trial | `548530173619` service-wiring / `service_wiring` | 1 of 1 | `needs-review` | `lock-changed` |

   No published group reads `compiler-candidate` now. The two reproductions under `docs/triage/` have no dependencies and still stand.
3. **A skipped release no longer stops the report.** `valid()` refused a matrix such as 0.0.28, 0.0.30, so one missing upstream tag would have failed every triage build with exit 2. Releases must still ascend. A window across a gap compares nothing: each pair is inconclusive with the reason `release-gap`, and never a regression or recovery. The published windows are adjacent, so their output is unchanged. `manual.py` and `tests/triage.py` recount with the same rule.

Gates on this commit, macOS arm64, Blood 0.0.26: `triage/` `blood check`, `lint` 0 findings and `test` 10 passed; `python3 tests/triage.py ./canary-triage` 10 passed; `python3 -m unittest discover -s automation` 93 passed; `automation/triage.py ./canary-triage --check`; `manual.py verify` (100 pinned projects, 3,753 project pairs, 22,518 verdicts, 4 triage row files). The root package and `tests/smoke.sh` were not rerun, because no root file changed.

**Open for Codex: deleted repositories.** LoserDenji/blood-racer, nntechnn/discord_rpc, santhosh-mw/grave-shift and xorwyrm/draconisplusplus-blood return 404 on GitHub. The scan publishes them as `worker-error`, which is in `live.RETRY`, so every run tries them again. All twelve of their checks in each live view are unknown. I did not change this, because it decides what the index counts.

## Not done, and not authorized

No release was created. Nothing was sent to the Blood repository or to any indexed project.

[![BloodPkg](https://bloodpkg.org/badge/samansalari/blood-canary.svg)](https://bloodpkg.org/pkg/samansalari/blood-canary/)

<p align="center">
  <img src="assets/blood-canary.png" width="100%" alt="An engraved yellow canary. One red pixel has fallen from its tail.">
</p>

<h1 align="center">Blood Canary</h1>
<p align="center"><strong>Catch breaking changes early.</strong><br>
Check one revision against several <a href="https://github.com/anomalyco/blood">Blood</a> compilers and see exactly where acceptance changes.</p>

<p align="center">
  <a href="#open-the-dashboard"><b>Open dashboard</b></a> &nbsp; · &nbsp;
  <a href="#regression-triage"><b>Regression triage</b></a> &nbsp; · &nbsp;
  <a href="site/latest.json"><b>Pinned benchmark</b></a> &nbsp; · &nbsp;
  <a href="site/live/latest.json"><b>Live index</b></a>
</p>

<p align="center">
  <a href="https://github.com/samansalari/blood-canary/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/samansalari/blood-canary?color=F5D547&amp;labelColor=191918"></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-E9E5DA?labelColor=191918"></a>
</p>

[Install](#install) · [Commands](#commands) · [Manual scans](#manual-scans) · [MCP](#agent-integration) · [LLM guide](llms.txt) · [Methodology](docs/AUTOMATION.md)

## One name changed

A library uses `std.sys.FileAdvice`. Will the next compiler accept it? Canary runs the same check on each toolchain and shows the first diagnostic at the release boundary.

```console
$ ./canary check ./probe "$OLD" "$NEW"
Blood Canary  /  ./probe

0.0.25  pass  none        360ms
0.0.26  fail  api-rename  279ms  [regression]
[load] rejected unbound_name: std.sys.FileAdvice is not bound
```

This abridged example comes from the [smoke test](tests/smoke.sh). Running `./canary preview ./probe "$OLD" "$NEW"` shows the target compiler's proposed edit.

```diff
-pub fn advise(x: std.sys.FileAdvice) -> std.sys.FileAdvice { x }
+pub fn advise(x: std.sys.AccessAdvice) -> std.sys.AccessAdvice { x }
```

## Install

Download the executable for macOS ARM64 or Linux x86-64 from [Releases](https://github.com/samansalari/blood-canary/releases/tag/v1.0.0). The binaries are unsigned. Verify the downloaded file against the release checksums before running it.

```sh
# macOS ARM64 example. On Linux use canary-1.0.0-linux-x86_64 and sha256sum.
shasum -a 256 canary-1.0.0-macos-arm64
chmod +x canary-1.0.0-macos-arm64
mv canary-1.0.0-macos-arm64 canary
./canary --version
```

Canary needs local compiler executables. Extract [Blood 0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25) and [Blood 0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) into separate directories. Keep each release's `std-store` and supporting files alongside its binary. The CLI never installs toolchains for you.

```sh
export OLD=/absolute/path/to/0.0.25/blood
export NEW=/absolute/path/to/0.0.26/blood
./canary check /path/to/project "$OLD" "$NEW"
```

### Build from source on main

```sh
git clone https://github.com/samansalari/blood-canary.git
cd blood-canary
"$NEW" build -o canary
./canary check . "$OLD" "$NEW"
sh tests/smoke.sh "$OLD" "$NEW"
```

## How to read a result

| Exit | Meaning | What to do |
| --- | --- | --- |
| 0 | All compiler checks passed | Run the project's own builds and tests |
| 1 | At least one explicit rejection and no unknowns | Inspect the diagnostic and compare adjacent versions |
| 2 | Inconclusive check or invalid usage | Check the toolchain, lockfile and offline dependencies first |

A **regression** means a pass followed by a rejection in the order supplied. It can reflect an intentional compiler change. Canary labels a pair **inconclusive** if either check could not complete. An unknown takes precedence over a rejection in the aggregate exit code. A process or I/O failure may leave an incomplete output stream.

## Open the dashboard

Download the [repository ZIP](https://github.com/samansalari/blood-canary/archive/refs/heads/main.zip), extract it and open **`site/index.html`**. Select **Live index** to search by repository, filter results and copy a badge. Keep the `site/` directory together for offline use. External source links need a connection.

The current reports live in Git. Each snapshot records the measurement time, checked commits and compiler versions. Scans and publication are manual. The old GitHub Pages site is frozen.

## Regression triage

[Read the ranked report](site/triage/report.md) · [Review the replays](docs/triage/README.md) · [Download the live trial groups](site/triage/live-trial.json) · [Run the minimal reproduction](docs/triage/trim-end-view/README.md)

**Which projects broke on upgrade?** The [Blood reader](triage/) compares adjacent compilers at one commit per project. It groups pass-to-rejection changes by diagnostic, ranks by affected projects and distinct owners, and picks a revision to replay. Unknown checks stay separate.

| Live upgrade trial · 3,753 projects | Regressions | Recoveries | Unknown pairs |
| --- | ---: | ---: | ---: |
| 0.0.26 → 0.0.27 | 601 | 9 | 200 |
| 0.0.27 → 0.0.28 | 0 | 0 | 172 |

Of the 601 regressions, 527 came from the [new Grant.source requirement](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L22). A much smaller group led to a [nine-line example](docs/triage/trim-end-view/main.blood) that reproduces a possible ownership diagnostic issue on macOS and Linux. Rejections can reflect intended changes.

Open **Regression triage** from any local dashboard, or open `site/triage/index.html` directly. Rebuild all four views from the saved measurements without running a scan.

```sh
python3 automation/manual.py triage --output ../triaged
```

See [input rules, group ordering and verification](docs/AUTOMATION.md#regression-triage). The analysis tool builds from source separately from the v1.0.0 CLI.

## Three views of compatibility

| Question | Data | How to interpret it |
| --- | --- | --- |
| Did a compiler change affect the same source? | [Pinned benchmark](#open-the-dashboard) · 100 revisions × 3 compilers | Uses the original lock. Compare adjacent columns. |
| Could a dependency refresh unblock it? | [Upgrade trial](#open-the-dashboard) · same 300 cells | Retry in a disposable copy with a refreshed lock, [the dependencies its lock pins](docs/AUTOMATION.md#dependencies-named-by-a-lock) and [pinned workspace inputs](docs/AUTOMATION.md#automatic-workspace-members). |
| What are people building now? | [Live index](#open-the-dashboard) · every validated public project × 3 compilers | Find a project, open its measured commit and compare the three columns. Switch to the live trial to see which checks a lock refresh unblocks. |

The live index overlaps the benchmark. Adding the two totals would double-count projects. A missing dependency, an incomplete checkout or a worker failure leaves a question open.

[Benchmark JSON](site/latest.json) · [Pinned SHAs](site/sources.tsv) · [Live trial](#open-the-dashboard) · [Live JSON](site/live/latest.json) · [Original macOS study](docs/FIELD-REPORT.md)

### Find your project in the live index

Search by owner or repository in the [original view](#open-the-dashboard) or [upgrade trial](#open-the-dashboard). Combine the result filter with **Checked**, **Reused** or **Waiting**. A waiting card links to its last measured commit. Expand **Coverage, queue and data downloads** to find projects awaiting their first check.

| When something changes | What Canary does |
| --- | --- |
| A repository appears or its default branch moves | Validate its tree and check the new commit in both modes. |
| A compiler digest or the classifier changes | Invalidate affected results, even when the version label stays the same. |
| A reviewed mirror or workspace recipe changes | Recheck its project. |
| A lock pins Git dependencies | Mirror exactly those commits as data, within [stated limits](docs/AUTOMATION.md#dependencies-named-by-a-lock). |
| Workspace members are missing from Git | Stage them from the official release the workspace pins, [when that is determined](docs/AUTOMATION.md#automatic-workspace-members). |
| Neither inputs nor discovery metadata changed | Reuse complete pairs of results and skip publication. |

Discovery combines GitHub topics, README mentions, root manifest searches, [Awesome Blood](https://github.com/neiii/awesome-blood) and benchmark repository names. To make a project discoverable, add the `blood-lang` topic and commit a root `package.blood` or `workspace.blood` alongside Blood source. [Eligibility and limits](docs/AUTOMATION.md#live-ecosystem-index) explain the public repository, tree and size checks. GitHub search can miss unindexed projects.

### Add a compatibility badge

Every project in the live index has a badge for each view. Open your project's card on the dashboard and copy the line under the badge, or write it yourself:

```markdown
[![Blood compatibility](https://raw.githubusercontent.com/samansalari/blood-canary/main/site/live/badge/trial/OWNER/REPO.svg)](https://github.com/OWNER/REPO)
```

Replace `OWNER/REPO` with the exact project name. Use `badge/original/` for the shipped lock. The dashboard snippet links to the measured commit. The image tracks the newest compiler in the published matrix and changes on a manual snapshot update. A missing prerequisite stays **unknown**. [Badge semantics](docs/AUTOMATION.md#compatibility-badges) · [Unknown reasons](docs/AUTOMATION.md#why-a-trial-check-stays-unknown)

### Blood 0.0.28 · full replay · 30 December 2026

**Live upgrade trials went from 1,599 unknowns to 306 on the same 7,506 checks.** Each check uses the same repository, commit and compiler version as the [previous snapshot](https://github.com/samansalari/blood-canary/tree/8cbb4d2/site). The table only includes Blood 0.0.26 and 0.0.27. The new release has no prior measurement.

| Matched checks | Checks | Unknown before | Unknown now | Reduction |
| --- | ---: | ---: | ---: | ---: |
| Benchmark · original | 200 | 110 | 86 | 21.8% |
| Benchmark · trial | 200 | 29 | 5 | 82.8% |
| Live · original | 7,506 | 3,966 | 2,889 | 27.2% |
| Live · trial | 7,506 | 1,599 | 306 | 80.9% |

Of the previously unknown live trials, **257 passed** and **1,045 were rejected**. Nine prior verdicts became unknown. Seven lost their source archives and two timed out. In the fixed benchmark, all 24 newly conclusive trials were manifest rejections. The replay used Linux x86-64 containers on Apple Silicon. Host performance and input availability can affect results.

#### What changed with 0.0.28?

On 0.0.28 alone the live trial recorded **2,116 passes, 1,465 rejections and 172 unknowns**. The same projects received the same trial verdicts on 0.0.27. With their original locks, 15 projects moved from passing to blocked by a version pin. The pinned benchmark trial recorded 59 passes, 37 rejections and 4 unknowns on 0.0.28.

| Current three-version window · 0.0.26 through 0.0.28 | Pass | Rejected | Unknown | Checks |
| --- | ---: | ---: | ---: | ---: |
| Benchmark · original | 106 | 66 | 128 | 300 |
| Benchmark · trial | 195 | 96 | 9 | 300 |
| Live · original | 4,790 | 2,246 | 4,223 | 11,259 |
| Live · trial | 6,983 | 3,798 | 478 | 11,259 |

All 3,753 published revisions were attempted again. **3,749 source trees were available**. Four repositories returned HTTP 404 and remain in the denominator as unknown. Two other checkouts were recovered by exact commit. No old rows were reused. This replay held the index fixed and did not discover new repositories.

Open **Compare snapshots** in the [offline dashboard](#open-the-dashboard) to inspect changes. [Matched counts and lost verdicts](site/comparison.json) · [Attempts and alternate sources](site/attempts.json) · [Mirrors and staged members](site/live/inputs.json) · [Replay method](docs/AUTOMATION.md#blood-0028-replay)

### Field note · Blood 0.0.24 → 0.0.26

**299 / 300 conclusive checks** in the Linux upgrade trial. Of 42 previously blocked checks, 27 passed and 14 produced explicit rejections. One project required a package missing from the target release.

[Inspect the 42 cells](docs/RECOVERY-0.0.26.md) · [Read the lockfile methodology](docs/AUTOMATION.md)

### Read the latest results from a terminal

```sh
base=https://raw.githubusercontent.com/samansalari/blood-canary/main/site
curl -fsSL "$base/latest.json" | jq '{versions, run, trial: .metrics.trial}'
curl -fsSL "$base/live/latest.json" | jq '{versions, run, repositories, coverage, reasons, inspection_pending, retry_pending, skipped: .discovery.skipped}'
```

## Commands

| Command | Result |
| --- | --- |
| `canary check DIR BIN...` | Human-readable results, in supplied order |
| `canary json DIR BIN...` | One schema 1 JSON report |
| `canary preview DIR OLD NEW` | Run the target toolchain's rewrite preview without --apply |
| `canary discover PARENT` | Sorted JSON paths to immediate child packages and workspaces |
| `canary scan PARENT BIN...` | One JSON line per discovered project |
| `canary mcp REPORT.json` | Read-only stdio tool serving one saved report |
| `canary inputs DIR` | JSON of what a checkout declares but does not contain: revisions its lock pins, absent workspace members, the toolchain pin and whether it carries patch files. Reads only |

Supply 1–16 compilers oldest first. JSON schema 1 carries `project`, ordered `rows`, adjacent `transitions` and `exit_code`. Each row includes the compiler path, version, verdict, category, evidence and elapsed milliseconds.

## What gets checked

Only `blood --json check` is compared. A pass does not guarantee a successful build, working tests or stable runtime behavior. Canary intentionally sets BLOOD_TOOLCHAIN=local in each child so a project pin cannot silently select another compiler. Offline mode can expose missing dependencies. Have them available before comparing. The first diagnostic determines the suggested category. Read the original evidence before acting.

Run only trusted toolchains and projects. Separate stores are not a sandbox. Children inherit the environment and use the project directory. Review reports before sharing them because paths, code snippets and local errors may appear. Use disposable checkouts. Run public submissions in an independently isolated environment.

## Migration, reports and automation

| Command | Output |
| --- | --- |
| `canary plan FILE` | Diagnostic guidance for JSON or JSONL |
| `canary dashboard FILE` | Standalone HTML with expandable rows and filters |
| `canary badge FILE` | SVG for one report |
| `canary badges FILE.jsonl OUT [NOTE]` | One compatibility SVG per `OWNER/REPO` report at `OUT/OWNER/REPO.svg` |
| `canary dashboard FILE BADGES_URL PAGE_URL` | The dashboard with each card's badge and Markdown line |
| `canary migrate DIR OLD NEW DEST` | New local tree rewritten and checked with NEW |
| `canary diff OLD_DIR NEW_DIR BIN` | Sorted JSON array of public signature and dependency differences |

The migration assistant requires trusted, standalone inputs. Choose a fresh destination outside the source. Normal files are copied, .git and .blood are skipped, and symlinks are refused. The copy may contain private files. The tool runs the official rewrite with --apply and --allow-dirty only on that copy, then checks the result. A failed migration can leave partial output. Review the diff and test manually before adopting changes. External path dependencies and unsupported rewrites may need manual intervention.

Diff compares public names and signatures from blood map --sig, root manifest and lockfile fingerprints, and canonical multiline LockedDep records. It is a review aid. It cannot prove semantic equivalence, detect every layout change, resolve overloads with identical keys or parse arbitrary lockfile formatting.

```sh
# Use a private absolute cache outside all source trees.
export CANARY_CACHE="$HOME/.cache/blood-canary"
rc=0
./canary scan ./projects "$OLD" "$NEW" > matrix.jsonl || rc=$?
./canary dashboard matrix.jsonl > index.html
./canary plan matrix.jsonl
echo "Scan exit $rc"
```

Caching reuses compiler stores keyed by resolved project and binary paths. Checks still run on every invocation. Use distinct cache roots for concurrent processes and clear old stores manually when switching compiler installations. Default runs use temporary stores. JSON reports use the same checks as the terminal output.

### Manual scans

Run from the root of a checkout of main. Verification uses Python 3.11+ and the checked-in files. Planning uses GitHub CLI. A project replay also needs Docker with Linux amd64 support, Git, curl, tar and a local Blood 0.0.26 compiler.

```sh
python3 automation/manual.py verify
python3 automation/manual.py plan
BLOOD_BIN="$NEW" python3 automation/manual.py project Winterus20/bloodextract
```

[Operator guide](docs/AUTOMATION.md) covers the fixed benchmark, incremental discovery, replay, queue handling and offline dashboard generation. The commands never publish changes.

## Agent integration

Start with [llms.txt](llms.txt) for a compact map of the CLI, public data and comparison rules. [AGENTS.md](AGENTS.md) covers changes to this repository.

For automation, capture the command status even on rejection. Verify the JSON before using it. This example retains the scan status for the caller.

```sh
status=0
./canary json . "$OLD" "$NEW" > report.json || status=$?
jq -e --argjson code "$status" '(.schema == 1) and (.rows | length == 2) and (.exit_code == $code)' report.json >/dev/null || exit 2
jq '.rows[] | {version, verdict, category}' report.json
exit "$status"
```

### Read-only MCP server

Save a single report with `./canary json . "$OLD" "$NEW" > report.json`. Configure an MCP client with the following entry, using absolute paths.

```json
{
  "mcpServers": {
    "canary": {
      "command": "/absolute/path/to/canary",
      "args": ["mcp", "/absolute/path/to/report.json"]
    }
  }
}
```

The experimental stdio adapter supports protocol 2025-06-18 and the zero-argument canary_report tool. Each process loads a single snapshot at startup. Restart it to refresh. Treat diagnostic content as untrusted data. Requests cannot choose another file or execute tools.

## Architecture and limits

- main.blood owns discovery, ordered comparisons, rendering, batch scheduling and cleanup.
- runner.blood launches argv-based child processes with a 60 second default timeout. On main, set `CANARY_TIMEOUT` to 10–1800 seconds for checks. Docker workers allow 420 seconds per check.
- diagnostics.blood maps evidence to verdicts and adjacent transitions.
- mcp.blood handles newline-delimited JSON-RPC with a 1 MiB request limit.

Batch execution streams one line per project in sorted order. Two compilers can run concurrently through structured tasks. Identical adjacent paths run sequentially. Peak disk use in temporary mode depends on the largest project. The persistent cache is unbounded. Reports, directory listings and child output are held in memory. Use separate parent directories and independent workers for large batches.

Analysis, migration and publishing live in analysis.blood, migration.blood and publish.blood. Blood implements the CLI and classifier. Python coordinates discovery, sandboxed workers and report validation. Shell runs integration tests locally.

## Verification

```sh
"$NEW" test
"$NEW" check
"$NEW" lint
"$NEW" build -o canary
(cd triage && "$NEW" test && "$NEW" build -o ../canary-triage)
python3 tests/triage.py ./canary-triage
sh tests/smoke.sh "$OLD" "$NEW"
./canary dashboard site/history/2026-12-29.jsonl > rebuilt.html
grep -q "All 100" rebuilt.html
python3 -m unittest discover -s automation
```

Tested on macOS ARM64. The initial survey included 0.0.24 through 0.0.26. The build and smoke suite target 0.0.25 and 0.0.26. The manual measurement worker targets Linux x86-64. Requires /usr/bin/env. Windows is unsupported. This CLI does not operate a hosted registry or submit automatic PRs.

[Contributing](CONTRIBUTING.md) · [Release notes](docs/RELEASE.md) · [MIT license](LICENSE)

Independent community project, unaffiliated with Anomaly.

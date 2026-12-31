# Manual compatibility scans

Run from the repository root on macOS or Linux. GitHub Actions is disabled. There is no scheduler. Each command runs once. The Git checkout is the source of published measurements.

## Operator guide

Use Python 3.11 or newer. Install Git, GitHub CLI with public API access, curl, tar and Docker with Linux amd64 support for scans. Set `BLOOD_BIN` to the host Blood 0.0.26 executable or put `blood` on PATH. The builder uses Docker even on Apple Silicon. Allow space for the toolchains, Git mirrors and container images.

```sh
python3 automation/manual.py verify
python3 automation/manual.py plan
python3 automation/manual.py project Winterus20/bloodextract
python3 automation/manual.py dashboard --output ../redrawn
python3 automation/manual.py triage --output ../triaged
python3 automation/manual.py benchmark --output ../benchmark
python3 automation/manual.py live --output ../rolling
```

Each example reads the current checkout independently. Use a fresh output path. Review and accept a benchmark snapshot before scanning the live cohort against it. A dashboard rebuild reads existing measurements and regenerates the live pages and badges without recording a run. Open `index.html` in the output. To accept a result, compare the entire output with `site/`, including removed badges. Replace the snapshot in a clean worktree, run `python3 automation/manual.py verify`, review the diff, then commit and push manually. Retain the last good snapshot if a check fails.

For `live`, choose at most one option. Use `--refresh-manifests` to update the saved search seeds, `--resume` for a fully inspected index, `--drain` to process outstanding work or a changed benchmark, `--replay` to recheck a bounded batch of published commits, or `--full-replay` to recheck all published commits in one snapshot. No pending work means no new output. GitHub Pages remains an archived view.

### Comparing snapshots

Keep both site directories. Run `python3 automation/compare.py OLD_SITE NEW_SITE` to compare both modes of each cohort. The command requires identical measured project names and commits, matching platforms and matching recorded live compiler digests. The shared totals exclude releases seen in only one snapshot. The `lost` list records every conclusive check that became unknown.

```sh
python3 automation/manual.py live --full-replay --output ../rechecked
python3 automation/compare.py site ../rechecked > ../comparison.json
```

A full replay holds the published revisions fixed and bypasses the normal 3,200-project batch limit. The same local concurrency limit applies. Allow several hours and keep the host awake. If discovery has moved since measurement, cards keep their measured commit links.

### Blood 0.0.28 replay

The 30 December 2026 run used the worker, Blood CLI and reporting code at [8cbb4d2](https://github.com/samansalari/blood-canary/tree/8cbb4d2). A local driver saved per-project checkpoints, used four concurrent workers and evaluated the fixed 100 before replaying all 3,753 published commits. The regular manager defaults to two concurrent workers. The Docker host was macOS ARM64 with Linux x86-64 emulation. The compiler limit was 420 seconds per check.

The [attempt log](../site/attempts.json) lists the measured results for each repeated project. Transient errors had a serial retry. Targeted checks also covered two unavailable archives and an unreadable source diagnostic. We selected an entire retry only if it reduced unknowns across cold, original and trial combined. Ties kept the first attempt. The shared columns used identical release digests. The previous historical run used a different host, so the paired comparison includes infrastructure effects.

- The exact commit of `librelifecode/av1enc` was available in [TheCoderMage/av1enc](https://github.com/TheCoderMage/av1enc/commit/c7e423c1fd5f4ed3b44295058353561f9d926a96). The original name remains the cohort key.
- For `Perquiro/drawblood3d`, the cached source archive's Git commit header matched the requested SHA. The attempt log records its SHA-256.
- `LoserDenji/blood-racer`, `nntechnn/discord_rpc`, `santhosh-mw/grave-shift` and `xorwyrm/draconisplusplus-blood` returned 404. The worker produced no compiler verdict. These 12 cells per view retain the existing `worker-error` category. The live metadata names the missing sources.
- `aintoniodev/teseo-blood` reached the time limit for each compiler twice, including a retry without other concurrent projects.

The [comparison](../site/comparison.json) separates the earlier and current three-release windows from the matched two-release subset. Use the two matched versions for before/after estimates. Use the 0.0.28 column to check a particular project's compatibility.

## Trigger and scope

`plan` checks the public releases of anomalyco/blood. It selects the oldest unrecorded stable vX.Y.Z release starting at v0.0.26 with a Linux x86-64 tarball and a SHA-256 digest. It includes the preceding two eligible versions. A backlog drains one release per invocation. Drafts, prereleases and missing assets are skipped. Delayed assets are reconsidered on the next invocation. A recorded version is not automatically rescanned if a tarball is replaced.

Use `benchmark --force` to refresh the newest release when no release is pending.

## Inputs and recovery

The same 100 public repositories and pinned revision IDs in site/sources.tsv are used on every run. This measures compiler changes against a fixed cohort. It says nothing about an untested later revision of a package. Update the cohort through code review. Keep the source list aligned with the coverage checks.

The CLI and dashboard are built from this repository in Blood 0.0.26. Python orchestrates GitHub, Docker, checksums, temporary directories and aggregation. Eight sequential parts share a toolchain set and a mirror store. At most two projects run concurrently. Only the Blood compiler checks the project. No third-party tests, applications or setup scripts run.

1. **Cold** starts with the checked-in files and a per-version empty package cache.
2. **Original** retries inconclusive checks after fetching locked packages. A changed lock invalidates the result. The source archive is never rewritten.
3. **Trial** tries package update or lock generation only for eligible unresolved cells, inside the disposable project copy. Completed verdicts are reused. A failed resolution retains the original result. Regenerated rows are marked individually. Comparing these rows can reflect dependency changes as well as compiler differences.

Every project has its own network-disabled, resource-limited Linux container. The local manager downloads pinned public source archives, verified toolchains and official tagged package mirrors before starting the worker. The worker has a read-only root, scratch filesystems and no publishing token. Pinned third-party Git dependencies come from local mirrors: the reviewed automation/mirrors.tsv list, and [every revision the project's own lock pins](#dependencies-named-by-a-lock). Dependencies without a locked commit, hosts other than GitHub, submodules, missing manifests and unsupported platforms can still leave unknowns, each with a [stated reason](#why-a-trial-check-stays-unknown). Each project is retried once on worker failure.

## Reading the data

Open latest.json for the selected versions, date, run ID, repository count and per-mode totals. The 300 cells in each view represent the same project/compiler pairs. Do not add the views as independent samples. History paths are relative to the site root.

| File under history/ | Contents |
| --- | --- |
| VERSION.json | Summary for this release |
| VERSION.jsonl | Original-lock results |
| VERSION-cold.jsonl | Empty-cache control |
| VERSION-trial.jsonl | Results with dependency recovery |
| VERSION-locks.json | Per-cell recovery state and SHA-256 of lockfiles before and after, in version order |

The original macOS report remains at history/2026-12-29.jsonl. Linux numbers should be compared within the same run before drawing conclusions about recovery. Local paths and compiler excerpts are excluded from automated publication. A rejection is an explicit compiler verdict. Missing prerequisites stay inconclusive.

## Deployment and recovery

Missing parts, invalid versions, a wrong cohort, more than five missing worker results or fewer than ten conclusive original results for a version stop the benchmark. The operator decides which complete snapshot to commit.

## Live ecosystem index

[Discovery](../automation/live.py) · [Snapshot metadata](../site/live/latest.json)

The live index lists every public Blood project that discovery can validate. It is separate from the 100 pinned benchmark revisions, which stay the reproducible control. Never merge the two sets of counts: many projects are in both.

### Discovery

On a discovery run [live.py](../automation/live.py) combines the following sources.

- Topics `blood-lang`, `bloodlang` and `blood-language`, plus README mentions of `anomalyco/blood`, `package.blood` or `workspace.blood`. Queries above GitHub’s 1,000-result limit split by creation date, down to seconds when necessary. An incomplete traversal stops publication.
- Public root manifests found by [code search](../automation/manifest_seeds.py). Queries split by file size. Use `--refresh-manifests` to request fresh results. If access is unavailable or the response shrinks sharply, discovery revalidates saved names. See `manifest_source` and `manifest_seeds` in the index. Run `python3 automation/manifest_seeds.py` with an authenticated GitHub CLI to rebuild the initial name list.
- The [Awesome Blood catalog](https://github.com/neiii/awesome-blood) and the 100 benchmark repository names. Live discovery resolves the current default branch independently of the benchmark revision.

All counts describe projects visible to these sources at discovery time. Search indexing delays and repositories outside those sources can leave gaps.

A repository is identified by its GitHub numeric ID, so a renamed repository or a different spelling of its name is counted once. A project enters the index only when all of these hold:

- It is public, not a fork, not archived and not listed in [live-exclude.tsv](../automation/live-exclude.tsv).
- Its default branch has a commit, and `package.blood` or `workspace.blood` is a file at the root of that commit.
- GitHub's disk estimate is at most 40,000 KiB.
- The recursive tree of the same commit is completely listed, has fewer than 30,000 entries and at most 38 MB of file content, has no symlinks or submodules, and contains at least one `.blood` file other than a manifest.

Discovery reads GitHub metadata only. It runs no code from a project. Each accepted project is pinned to the 40-character commit ID that discovery saw, and the worker downloads exactly that commit. `index.json` gives, for each project, the commit, the sources that named it, the date it was first seen and the reason it was accepted. `latest.json` counts every excluded candidate by reason under `discovery.skipped`.

### Incremental checks

The cache unit is a project and its pair of reports. Both commits and the ordered versions must match. The SHA-256 input key includes the commit, compiler digests, builder, container image reference, measurement code and policy version, applicable mirror entries and revision-specific workspace recipe. Mirrors and members derived from a checkout need no entry of their own: they are a function of the commit and of the hashed code that reads it. A missing mode or changed key schedules both modes. Bump `MEASUREMENT` for changes to the measurement environment outside the hashed files. The container tag alone cannot detect a changed image behind the same tag.

A run inspects up to 700 new trees and checks up to 3,200 projects across at most 32 shards, with two concurrent projects across the entire local run. Previously queued work goes first. Transient worker, timeout, resource, process and malformed-output errors in either mode get one additional incremental retry per unchanged input, as does a mirror or an official release that could not be downloaded. Persistent errors remain visible. Use **replay** for a deliberate recheck.

The dashboard distinguishes the discovered SHA in `index.json` from the measured SHA in each report. A waiting project can retain earlier rows when the compiler set still matches. With different toolchains the old columns are omitted. A project awaiting its first result appears in the queue. The `--drain` option processes outstanding checks against the same index when tree inspection is complete and the benchmark is unchanged. Manual **resume** uses the fully inspected index without fetching new heads. A no-op skips workers and rendering. Metadata-only changes render without workers.

Read `coverage.indexed`, `published`, `checked`, `reused` and `waiting` together. Checked plus reused equals published. Waiting can overlap reused. `index.json.deferred` lists pending tree inspections. `latest.json` includes `inspection_pending`, `retry_pending`, the scan `backlog`, scheduling `reasons`, per-project `inputs` and compiler digests in `toolchains`.

Workers are the same sandboxed workers as the benchmark, with the same three compilers and the same original and trial modes.

### Published files

All paths are relative to `live/`. Resolve `data` and `trial.data` from `latest.json` instead of assuming a file name.

| File | Contents |
| --- | --- |
| `latest.json` | Run, date, compiler versions, commit map, totals for both modes, discovery counts and coverage |
| `original.jsonl`, `trial.jsonl` | One schema 1 record per project with the `commit` that was checked |
| `index.json` | The discovery index described above |
| `history.jsonl` | One line per run: coverage and verdict counts per compiler for both modes |
| `changes.jsonl` | One line per verdict that changed between two runs, with both commits |
| `inputs.json` | For each project that was given something: every mirror with its URL, commit, tree, origin and status, and the workspace members that were staged or the reason they were not |
| `badge/original/OWNER/REPO.svg`, `badge/trial/OWNER/REPO.svg` | One [compatibility badge](#compatibility-badges) per project and view |
| `index.html`, `trial.html` | The two dashboards. Each project name links to the checked commit, and each card carries its badge and an anchor `#OWNER/REPO` |

`changes.jsonl` gives a cause for each change. `project-revision` means the project moved to another commit. `recheck-of-same-revision` means the same commit and the same compiler gave another verdict, which points at dependencies or infrastructure. The same compiler version judged both rows, so a change in this file is never evidence of a compiler regression. Compare compilers within one row, and use the pinned benchmark for trends across releases.

The folder `live/history/` holds the first runs of the earlier 16-project rolling sample. Later runs do not add to it.

### Publication safeguards

Any of these stops a run before deployment, and the last published index stays in place:

- A GitHub answer that is incomplete: an API error, a search that returns under 90% of the count it reports, an empty answer for the main topic, a catalog with fewer than 20 repositories, or more than 5% of tree lookups failing.
- An index that would shrink below 60% of the previous one.
- A missing shard, or a shard that reports projects it was not given.
- Worker failures for more than 5% of the projects checked in the run (more than two when under 60 were checked) for any compiler.
- No conclusive result in the whole index.
- A compiler set that differs from the benchmark's.

Before a snapshot is accepted, `python3 automation/manual.py verify` reconciles both live reports, rendered commit links, queue labels, metrics and discovery totals. It compares the full set of badge paths, accessible labels, titles and visible text with the newest verdicts. A mirror record must include a full commit ID and a successful mirror must include a Git tree ID.

## Offline recovery

The builder derives the Git mirror directory name with Blood's `blood.pkg.git-mirror.v1` key. After the cold check, workers copy the supplied bare repositories and the matching official release mirror into a fresh per-version Git cache. The package manager resolves with `--offline` and creates its own receipts. A Git object alone does not certify a dependency. The shipped copy is kept intact. The only workspace staging exceptions in trial mode are described below.

For an audit, compare the same versioned file at two Git revisions. A forced run refreshes the release paths. Git retains the prior snapshot. Historical lock digests recorded before the worker cleanup fix may be null even when a lock was present.

The downloader enforces a 40 MB compressed limit on every source archive, independent of the limits that live discovery applies.

Run `python3 automation/manual.py project OWNER/REPO` with the exact name from either cohort. The fixed cohort wins on overlap. The command reports the three versions, modes, commit, lock hashes and supplied inputs without updating statistics.

## Dependencies named by a lock

A project's `package.lock` names each Git dependency by URL, ref and 40-character commit. That is the only statement Canary accepts about which revision a dependency is. Before the worker starts, `canary inputs` reads the lock inside the sandbox and prints those triples as data. The local manager validates them again, then downloads each commit into a bare repository and hands it to the offline worker.

| Rule | How it is enforced |
| --- | --- |
| Immutable revision | Only a full commit ID from the lock is fetched. A tag in the lock must still name that commit upstream, otherwise the lock cannot be reproduced. A branch is held at the locked commit. |
| Data only | `git fetch --depth=1 --no-tags --no-recurse-submodules` over HTTPS into a bare repository created without a template, so there are no hooks, no checkout, no submodules and no credentials. Object checks are on. Nothing from a dependency is executed. |
| Bounded | At most 24 lock-derived fetch attempts per project, 96 MB per downloaded pack and 90 seconds per fetch. |
| One host | `https://github.com/OWNER/REPO` only. Other hosts need a reviewed entry in automation/mirrors.tsv. |
| Shared | A commit is downloaded once per local run and reused by every project that locks it. |
| Recorded | `inputs.json` lists the URL, commit, Git tree ID, ref, origin (`reviewed` or `lock`) and status of every mirror, staged or not. |

A lock that pins an official Blood revision other than the release under test gets that revision added to the worker's copy of the official mirror. Release tags are never replaced.

The upgrade trial therefore refreshes a lock against the compiler under test while third-party dependencies stay at the commits the shipped lock names. A dependency without a lock entry has no immutable revision and is not fetched.

## Automatic workspace members

Some projects list workspace members that Git does not contain, because a setup script copies official Blood packages into the tree. Canary never runs that script. It stages the members itself only when the checkout determines the answer:

1. the root `workspace.blood` pins a `toolchain` that is an official release,
2. every absent member is a package at the same path in that release, and
3. the checkout carries no `.patch` or `.diff` file, which would mean the members are generated instead of copied.

The official release is fetched once per local run at the commit its tag names. Members are staged in the trial copy only, and never over a file the project ships.

A pass is reported as a pass. A rejection needs two more things before it counts, because a setup script may change the packages it copies:

- The first rejection must be located in the project's own files. Inside a staged package the row stays unknown as `member-rejected`, because the project's files were not judged.
- The same staged tree must pass under at least one compiler in the run. Otherwise nothing shows the staged members are the ones the project builds against, and the row stays unknown as `member-unverified`. `inputs.json` records the outcome as `control`. The two reviewed recipes below take precedence. The original and cold views always keep the missing-member result.

In the 50 live projects with absent members on 30 December 2026, every project that names its Blood source revision in its own setup files (7 of 7) names the release its `toolchain` pins.

## Why a trial check stays unknown

A reason is a category on the row. It never turns into a pass or a rejection.

| Category | Meaning |
| --- | --- |
| `compiler-store` | Blood could not read its compiler store. Eligible for one retry on the next incremental run |
| `mirror-unlocked` | The package manager asked for a revision the lock does not pin, or there is no lock |
| `mirror-host` | The lock names a host other than GitHub |
| `mirror-limit` | More than 24 mirrors, or a download over 96 MB |
| `mirror-ref-moved` | A locked tag no longer names the locked commit upstream |
| `mirror-unavailable` | The locked commit could not be downloaded. Retried once |
| `mirror-missing` | A dependency was unavailable and the checkout could not be inspected |
| `official-package-missing` | The official release under test has no package of that name |
| `authority-approval` | The refreshed dependencies ask for authority that only the maintainer can approve |
| `manifest-refused` | The package manager refuses the manifests once dependencies resolve |
| `member-unpinned` | Members are absent and the workspace pins no official release |
| `member-not-official` | An absent member is not a package at that path in the pinned release |
| `member-patched` | Members are absent and the checkout carries patch files |
| `member-rejected` | The compiler rejects a staged official package |
| `member-unverified` | A staged rejection cannot be located in a shipped file, or the staged tree has no passing control |
| `member-overlap` | A staged member would replace a shipped file |
| `member-unavailable` | The pinned release could not be downloaded. Retried once |

A manifest that the compiler itself refuses at a stated line and column of the checkout's own `package.blood` or `workspace.blood` is a rejection (`manifest-schema`), as is a construct the compiler reports as unsupported. A refusal located in a fetched dependency stays unknown.

## Compatibility badges

Each live dashboard rebuild draws two SVG badges per live project from the same rows as the dashboards:

```text
https://raw.githubusercontent.com/samansalari/blood-canary/main/site/live/badge/original/OWNER/REPO.svg
https://raw.githubusercontent.com/samansalari/blood-canary/main/site/live/badge/trial/OWNER/REPO.svg
```

Each SVG contains the newest measured compiler version and its verdict, one of `pass`, `rejected` or `unknown`. Trial badges include the words `upgrade trial`. The Blood CLI draws them from JSONL. A live snapshot replaces the badge directory in the output copy, removing departed projects. Raw GitHub URLs track main and image proxies can cache older responses.

## Reviewed workspace inputs

Two exact repository revisions declare required workspace directories that Git does not contain. The original and cold modes retain the missing-member result. In trial mode [members.py](../automation/members.py) stages additional files only for the reviewed repository and commit pair. The archive reader accepts only bounded regular files and directories. Project setup scripts are never executed.

- [Blotion setup](https://github.com/OxFrancesco/blotion/blob/0ceb18a1d53da0a4cc0bb6bebe21515fe48d23ac/setup.sh) specifies six package directories from [Blood 0.0.19](https://github.com/anomalyco/blood/tree/2d107f137191b2c89b36998034017627a48fbf34/pkg).
- [Blade dependency staging](https://github.com/ryuzcorp/blade/blob/f37fc78488e11eeb4e1d333d63848a1352f41073/scripts/deps.sh) specifies three trees from [Blood 0.0.25](https://github.com/anomalyco/blood/tree/427981f4d5a53da52eaa1f70b75170bd23c2de46/pkg). The worker reproduces the manifest edits, checks the ordered filenames and contents of all 14 patches against a single pinned SHA-256 digest, applies them with zero fuzz and renames the vendored TLS namespace. This is a reconstruction of the project's declared setup.

Lock metadata marks staged trials as `restored`, `restored-refreshed` when the lock was also regenerated, or `restored-blocked` when dependency resolution failed. A rejection in a staged checkout does not identify which component caused it. Automatic recovery never applies these recipes to a newer revision.

Use `live --replay` for a controlled comparison on the measured commits. It records `replay_of` and prioritizes inconclusive results within the 3,200-project limit.

## Regression triage

Run `python3 automation/manual.py triage --output ../triaged` to regenerate the report from the four current JSONL files in a scratch directory. This builds the [Blood reader](../triage/) locally. It uses no Docker, network, project compiler checks or GitHub Actions. Open `../triaged/triage/index.html` or read `../triaged/triage/report.md`. New benchmark, live and dashboard snapshots include updated triage. The benchmark may advance before Live. Each report uses its own cohort’s release window.

To inspect a single snapshot or check the published results locally, run the following from the repository root with `BLOOD_BIN` set to an absolute path.

```sh
(cd triage && "$BLOOD_BIN" test && "$BLOOD_BIN" build -o ../canary-triage)
./canary-triage site/live/trial.jsonl > /tmp/live-trial.json
./canary-triage ../sample-report live/trial site/live/trial.jsonl
python3 tests/triage.py ./canary-triage
python3 automation/triage.py ./canary-triage --check
python3 automation/manual.py verify
```

The single-file command emits JSON to stdout after validating the full input. The second form writes combined `report.json` and `report.md` from one or more name and file pairs. Use a disposable output directory. Both forms reject invalid matrices and unpinned local reports. The combined form retains a bounded file buffer (128 MiB per file) to hash the exact bytes it decodes. The single-file form reads one line at a time. Both limit lines to 1 MiB.

### Input and ordering

- Use schema 1 rows from a single platform, cohort and mode. Every project needs one GitHub name, one nonzero 40-character lowercase commit SHA and 2–64 ordered compiler rows. The file must have one common window. Repository and owner identities ignore ASCII case. A syntactically valid pin does not prove checkout provenance. The manual command also verifies the published source lists.
- Use stable releases in ascending order. Two releases are adjacent when the patch increases by one, or when the next minor or major starts at patch zero. Compiler names must match `blood-{version}`. The reader rejects mixed, repeated or reversed versions. It never sorts a malformed window into validity. A skipped release does not stop the report: its window compares nothing, and every pair in it is inconclusive with the reason `release-gap`.
- Recompute transitions from verdicts. Count an `error` on either side as one inconclusive pair. When both sides are unknown, record the later category. Never bridge a gap. A `pass` followed by `fail` is a regression and the reverse is a recovery.
- Group each direction separately by version pair, failing category and public rule code. Strip the two known workspace and lock prefixes. Only lowercase rule identifiers and underscores, up to 64 bytes, are retained. An empty rule means category-only evidence. Rank by project count, then distinct owners, then the version strings, category and code. Order members by project name.
- Prefer a representative without lock regeneration at either end, then the fastest passing check, then the first project name. A missing regeneration marker does not guarantee identical dependency trees. The `refreshed` count refers to the target compiler. `reason` explains the group’s label. A group reads `lock-changed` only when every member regenerated a lock at either end, and that test comes before any release-specific hint. When only some members did, the hint applies if there is one, and the group reads `needs-review` otherwise. The reader keeps identities, event records and counters in memory, then sorts the events. It never mutates the measured matrix.

### Output and verification

The [combined report](../site/triage/report.json) contains sections with source hashes and stable group IDs. The four per-view JSON files include all affected commit pins in `groups[].items`, recoveries, per-pair totals and counts of unknown transitions by category. [Checksums](../site/triage/SHA256SUMS) cover both metadata files, all four inputs and the rendered reports. `automation/triage.py --check` rebuilds the combined report with the reader and compares it byte for byte, so an edited report is refused even when its checksum line was updated to match. The manual verifier runs without the reader. It recounts transitions and membership independently, and cannot recheck labels, owners or representatives. The integration test compares every group and reruns the reader in reverse file order.

Triage is a separate Blood package outside the measurement fingerprint. Changing its code or rendering the pages does not invalidate verdicts. Run the [replay guide](triage/README.md) before attributing a compiler change to a specific cause.

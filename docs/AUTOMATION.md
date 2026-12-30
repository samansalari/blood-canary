# Release-driven compatibility scans

[Workflow runs](https://github.com/samansalari/blood-canary/actions/workflows/pages.yml) · [Production matrix](https://samansalari.github.io/blood-canary/) · [Upgrade trials](https://samansalari.github.io/blood-canary/trial.html)

## Trigger and scope

At minute 17 each hour, the default branch checks all public releases of anomalyco/blood. It selects the oldest unrecorded stable vX.Y.Z release starting at v0.0.26 with a Linux x86-64 tarball and a SHA-256 digest. It includes the preceding two eligible versions. A backlog drains one release per invocation. Drafts, prereleases and missing assets are skipped. Delayed assets are reconsidered at the next poll. A recorded version is not automatically rescanned if a tarball is replaced.

The scheduled check uses GitHub Actions, which can delay runs or disable schedules after 60 days of public repository inactivity. Run the workflow manually from main to catch up. Select **force** to refresh the latest release if no release is pending. There is no upstream webhook or polling daemon to configure.

## Inputs and recovery

The same 100 public repositories and pinned revision IDs in site/sources.tsv are used on every run. This measures compiler changes against a fixed cohort. It says nothing about an untested later revision of a package. Update the cohort through code review. Keep the source list aligned with the coverage checks.

The CLI and dashboard are built from this repository in Blood 0.0.26. Python orchestrates GitHub, Docker, checksums, temporary directories and aggregation. Eight runners split the cohort, each running at most two independent projects concurrently. Only the Blood compiler checks the project. No third-party tests, applications or setup scripts run.

1. **Cold** starts with the checked-in files and a per-version empty package cache.
2. **Original** retries inconclusive checks after fetching locked packages. A changed lock invalidates the result. The source archive is never rewritten.
3. **Trial** tries package update or lock generation only for eligible unresolved cells, inside the disposable project copy. Completed verdicts are reused. A failed resolution retains the original result. Regenerated rows are marked individually. Comparing these rows can reflect dependency changes as well as compiler differences.

Every project has its own network-disabled, resource-limited Linux container. The runner downloads pinned public source archives, verified toolchains and official tagged package mirrors before starting the worker. The worker has a read-only root, scratch filesystems and no publishing token. The reviewed automation/mirrors.tsv list supplies pinned third-party Git dependencies from local mirrors. Arbitrary remote Git dependencies, submodules, missing manifests and unsupported platforms can still leave unknowns. Each project is retried once on worker failure.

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

No new eligible release means no scan or deployment. Missing shards, invalid versions, a wrong cohort, more than five missing worker results for one version or fewer than ten conclusive original results for a version prevent publication. Review the failing job before rerunning. The Pages job only deploys the rendered site. A separate job records published results on main after successful deployment. A failed history push leaves the release pending. To restore an earlier snapshot, restore the reviewed site files from Git and redeploy through the repository's Pages settings or rerun a known-good deployment while its artifact remains available.

## Live ecosystem index

[Workflow](../.github/workflows/live.yml) · [Dashboard](https://samansalari.github.io/blood-canary/live/) · [Machine-readable index](https://samansalari.github.io/blood-canary/live/latest.json)

At 03:43 UTC each day and after a new benchmark snapshot, discovery queries GitHub for recently updated public repositories tagged `blood-lang`. The first 16 distinct non-fork, non-archived projects with a root package or workspace manifest are selected from at most two pages of 25 candidates. Each manifest and commit ID come from the same default-branch Git tree. Topic coverage and recency bias the sample. This is neither a census nor a ranking.

Four shards use the benchmark's three compiler versions. Each live run publishes original-lock results at `live/history/RUN-ATTEMPT/original.jsonl` and upgrade results at the sibling `trial.jsonl` with a `summary.json` containing the commit map. Resolve the latest data URL relative to `live/`. Compare compilers within the same run. A project may change between runs or leave the sample. Never merge these counts with the fixed cohort.

Incomplete discovery, mismatched shards, a column with no conclusive results or more than two worker errors in one column stop deployment. A duplicate release event skips an already indexed benchmark run. Manual runs on main force a new sample. Deployments share a queue with the pinned benchmark.

## Offline recovery

The builder derives the Git mirror directory name with Blood's `blood.pkg.git-mirror.v1` key. After the cold check, workers copy reviewed bare repositories and the matching official release mirror into a fresh per-version Git cache. The package manager resolves with `--offline` and creates its own receipts. A Git object alone does not certify a dependency. The shipped copy is kept intact. The only workspace staging exceptions in trial mode are described below.

For an audit, compare the same versioned file at two Git revisions. A forced run refreshes the release paths. Git retains the prior snapshot. Historical lock digests recorded before the worker cleanup fix may be null even when a lock was present.

Live discovery skips repositories whose GitHub disk estimate exceeds 40,000 KiB. Before selecting a head it checks the recursive tree for actual Blood source, complete enumeration, fewer than 30,000 entries, at most 38 MB of file content, and no symlinks or submodules. The downloader independently enforces a 40 MB compressed limit.

Use [Replay pinned project](../.github/workflows/replay.yml) on main with the exact owner/repository from the benchmark or the latest live index to rerun a single project. The pinned cohort takes precedence on overlap. Three independent jobs report the compiler, commit, mode, lock hashes and result without publishing or updating benchmark statistics.

## Reviewed workspace inputs

Two exact repository revisions declare required workspace directories that Git does not contain. The original and cold modes retain the missing-member result. In trial mode [members.py](../automation/members.py) stages additional files only for the reviewed repository and commit pair. The archive reader accepts only bounded regular files and directories. Project setup scripts are never executed.

- [Blotion setup](https://github.com/OxFrancesco/blotion/blob/0ceb18a1d53da0a4cc0bb6bebe21515fe48d23ac/setup.sh) specifies six package directories from [Blood 0.0.19](https://github.com/anomalyco/blood/tree/2d107f137191b2c89b36998034017627a48fbf34/pkg).
- [Blade dependency staging](https://github.com/ryuzcorp/blade/blob/f37fc78488e11eeb4e1d333d63848a1352f41073/scripts/deps.sh) specifies three trees from [Blood 0.0.25](https://github.com/anomalyco/blood/tree/427981f4d5a53da52eaa1f70b75170bd23c2de46/pkg). The worker reproduces the manifest edits, checks the ordered filenames and contents of all 14 patches against a single pinned SHA-256 digest, applies them with zero fuzz and renames the vendored TLS namespace. This is a reconstruction of the project's declared setup.

Lock metadata marks staged trials as `restored`, `restored-refreshed` when the lock was also regenerated, or `restored-blocked` when dependency resolution failed. A rejection in a staged checkout does not identify which component caused it. Automatic recovery never applies these recipes to a newer revision.

For a controlled comparison after a worker change, select **replay** on the manual Live ecosystem index workflow. It reuses the last 16 recorded SHAs and records `replay_of` in the new summary. Scheduled discovery continues to rotate the sample.

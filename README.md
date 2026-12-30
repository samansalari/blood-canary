# Blood Canary

[![CI](https://github.com/samansalari/blood-canary/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/samansalari/blood-canary/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/samansalari/blood-canary)](https://github.com/samansalari/blood-canary/releases/latest)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

Blood Canary runs `blood check` against the same checkout with multiple [Blood](https://github.com/anomalyco/blood) compilers. It reports where acceptance changed, shows the first diagnostic and previews migrations before you touch your source.

[Explore the compatibility matrix](https://samansalari.github.io/blood-canary/) · [Download v1.0.0](https://github.com/samansalari/blood-canary/releases/tag/v1.0.0) · [GitHub Action](#github-action) · [MCP](#agent-integration)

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

### Build from source

```sh
git clone --branch v1.0.0 https://github.com/samansalari/blood-canary.git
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

## Initial field results · macOS, December 2026

In a [sample of 100 repositories](docs/FIELD-REPORT.md), 33 produced conclusive results across all three releases. Four passed on 0.0.25 and were rejected on 0.0.26. All four transitions repeated in fresh stores. Of the 196 inconclusive cells, 146 involved a lock reference for another toolchain. The sample cannot establish an ecosystem-wide failure rate.

| Blood | Pass | Rejected | Inconclusive |
| --- | ---: | ---: | ---: |
| 0.0.24 | 32 | 1 | 67 |
| 0.0.25 | 36 | 1 | 63 |
| 0.0.26 | 29 | 5 | 66 |

[Raw JSONL](https://samansalari.github.io/blood-canary/history/2026-12-29.jsonl) · [Pinned commits](https://samansalari.github.io/blood-canary/sources.tsv) · [Snapshot metadata](https://samansalari.github.io/blood-canary/latest.json)

## Commands

| Command | Result |
| --- | --- |
| `canary check DIR BIN...` | Human-readable results, in supplied order |
| `canary json DIR BIN...` | One schema 1 JSON report |
| `canary preview DIR OLD NEW` | Run the target toolchain's rewrite preview without --apply |
| `canary discover PARENT` | Sorted JSON paths to immediate child packages and workspaces |
| `canary scan PARENT BIN...` | One JSON line per discovered project |
| `canary mcp REPORT.json` | Read-only stdio tool serving one saved report |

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

### GitHub Action

After checking out a trusted project and installing both toolchains, add this step. The candidate builds Canary. The [CI workflow](.github/workflows/ci.yml) shows pinned downloads with SHA-256 verification.

```yaml
- uses: samansalari/blood-canary@v1.0.0
  id: compatibility
  with:
    project: .
    baseline: /absolute/path/to/0.0.25/blood
    candidate: /absolute/path/to/0.0.26/blood
```

Outputs are report and directory. The latter contains report.json, index.html and badge.svg. By default any rejection fails the step. Set fail-on-rejection to "false" to allow rejections. Unknowns still fail. Do not expose unreviewed artifacts from private checkouts.

### Automatic release scans

[Scan status](https://github.com/samansalari/blood-canary/actions/workflows/pages.yml) · [Original locks](https://samansalari.github.io/blood-canary/) · [Upgrade trial](https://samansalari.github.io/blood-canary/trial.html) · [Statistics](https://samansalari.github.io/blood-canary/latest.json)

Every hour GitHub Actions checks for new stable Blood releases with verified Linux x86-64 assets. Each new matrix compares the same 100 pinned projects on three compilers. An offline worker first checks a cold cache, then fetches matching dependencies from a local mirror. A separate upgrade trial can regenerate a blocked lockfile. The original verdict remains visible. The workflow publishes the dashboard and records versioned history after validation. [Methodology and manual reruns](docs/AUTOMATION.md).

## Agent integration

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
- runner.blood launches argv-based child processes with a 60 second timeout per invocation.
- diagnostics.blood maps evidence to verdicts and adjacent transitions.
- mcp.blood handles newline-delimited JSON-RPC with a 1 MiB request limit.

Batch execution streams one line per project in sorted order. Two compilers can run concurrently through structured tasks. Identical adjacent paths run sequentially. Peak disk use in temporary mode depends on the largest project. The persistent cache is unbounded. Reports, directory listings and child output are held in memory. Use separate parent directories and independent workers for parallel CI shards.

Analysis, migration and publishing live in analysis.blood, migration.blood and publish.blood. All application logic is Blood. Shell scripts and YAML handle integration tests and CI.

## Verification

```sh
"$NEW" test
"$NEW" check
"$NEW" lint
"$NEW" build -o canary
sh tests/smoke.sh "$OLD" "$NEW"
./canary dashboard site/history/2026-12-29.jsonl > rebuilt.html
grep -q "All 100" rebuilt.html
python3 automation/test_scan.py
```

Tested on macOS ARM64. The initial survey included 0.0.24 through 0.0.26. The build and smoke suite target 0.0.25 and 0.0.26. GitHub Actions exercises the build, smoke suite and composite action on Ubuntu 24.04 x86-64. Requires /usr/bin/env. Windows is unsupported. This CLI does not operate a hosted registry or submit automatic PRs.

[Contributing](CONTRIBUTING.md) · [Release notes](docs/RELEASE.md) · [MIT license](LICENSE)

Independent community project, unaffiliated with Anomaly.

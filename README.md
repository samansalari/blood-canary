# Blood Canary 1.0

![Canary self-check on 0.0.25 and 0.0.26](site/badge.svg)

**100 repositories · 300 checks · 4 repeated pass-to-fail transitions.** 33 repositories were fully comparable. [Read the field report](docs/FIELD-REPORT.md) or download [the offline dashboard](site/index.html).

**Find the first failing Blood version in a matrix. Preview the migration before changing your code.**

A local compatibility checker written in [Blood](https://github.com/anomalyco/blood). Bring two compiler binaries and a checkout. Canary runs the same check with each binary, keeps compiler stores separate and preserves the first diagnostic. No account, remote runner or package registry required.

### A real release boundary

The included smoke test uses a function whose argument and return type are both `std.sys.FileAdvice`. Here is an abridged run on macOS ARM64.

```text
0.0.25  pass  none
0.0.26  fail  api-rename  [regression]
[load] rejected unbound_name: std.sys.FileAdvice is not bound
renamed to std.sys.AccessAdvice in 0.0.26
```

The target compiler's migration preview shows the fix.

```diff
-pub fn advise(x: std.sys.FileAdvice) -> std.sys.FileAdvice { x }
+pub fn advise(x: std.sys.AccessAdvice) -> std.sys.AccessAdvice { x }
```

The test checks that the preview preserved the original bytes, then checks a repaired copy with 0.0.26.

## Quick start

Use the [0.0.26](https://github.com/anomalyco/blood/releases/tag/v0.0.26) toolchain to build. Extract [0.0.25](https://github.com/anomalyco/blood/releases/tag/v0.0.25) separately for the demo. Keep each release's std-store and supporting files beside its binary. Set OLD and NEW to absolute executable paths.

```sh
export OLD=/path/to/0.0.25/blood
export NEW=/path/to/0.0.26/blood
"$NEW" build -o canary
./canary check . "$OLD" "$NEW"
sh tests/smoke.sh "$OLD" "$NEW"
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

Supply 1–16 compilers oldest first. A regression marks a pass followed by an explicit rejection. A transition across an error is inconclusive. A rejection by both versions is still-failing. A fail followed by pass is recovered. A pass on both is stable. Canary does not infer a compiler bug from a changed result.

Matrix exit codes are **0** for all pass, **1** for a rejection and **2** for an inconclusive check or usage error. Errors take precedence. Host I/O failures can terminate a run before a complete report. Check stdout before consuming it. Preview returns the rewrite result, independently of matrix verdicts.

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

Caching reuses compiler stores keyed by resolved project and binary paths. Checks still run on every invocation. Use distinct cache roots for concurrent processes and clear old stores manually when switching compiler installations. Default runs use temporary stores. Only check and scan benefit from reuse.

### GitHub Action

This repository is also a composite action. In a workflow with this source checked out at ./.canary-action and both compilers already installed, add the step below. The candidate must be able to build Canary. CI in this repository demonstrates download and verification.

```yaml
- uses: ./.canary-action
  id: compatibility
  with:
    project: .
    baseline: /absolute/path/to/0.0.25/blood
    candidate: /absolute/path/to/0.0.26/blood
```

Outputs are report and directory. The latter contains report.json, index.html and badge.svg. By default any rejection fails the step. Set fail-on-rejection to "false" to allow rejections. Unknowns still fail. Do not expose unreviewed artifacts from private checkouts.

### Static site and history

Open site/index.html directly or publish the reviewed site/ tree via the manual Pages workflow. latest.json points to the current JSONL snapshot and sources.tsv. Retain dated snapshots under history/. Sanitize compiler paths and diagnostic snippets before sharing. The workflow deploys existing files and never downloads outside projects.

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
cmp rebuilt.html site/index.html
```

Tested on macOS ARM64. The initial survey included 0.0.24 through 0.0.26. The build and smoke suite target 0.0.25 and 0.0.26. Linux CI is provided but requires verification on GitHub. Requires /usr/bin/env. Windows is unsupported. This CLI does not operate a hosted registry or submit automatic PRs.

[Contributing](CONTRIBUTING.md) · [Release notes](docs/RELEASE.md) · [MIT license](LICENSE)

Independent community project, unaffiliated with Anomaly.

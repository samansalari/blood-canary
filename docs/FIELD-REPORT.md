# Four compatibility changes in 100 Blood repositories

29 December 2026 · macOS ARM64 · Blood 0.0.24, 0.0.25 and 0.0.26

We ran 300 offline compiler checks on pinned source archives. Four projects passed on 0.0.25 and were rejected on 0.0.26. All four transitions repeated in separate fresh stores. A change in compiler acceptance can reflect an intentional rule change. It does not establish a compiler defect or a defect in the latest project release.

| Toolchain | Pass | Explicit rejection | Inconclusive |
| --- | ---: | ---: | ---: |
| 0.0.24 | 32 | 1 | 67 |
| 0.0.25 | 36 | 1 | 63 |
| 0.0.26 | 29 | 5 | 66 |

Across all three versions, 28 projects passed every check, one was rejected throughout and four showed the transition above. **67 repositories lacked at least one conclusive result**. That makes 33 fully comparable repositories. The sample is unsuitable for estimating an ecosystem-wide failure rate.

## Repeated transitions

| Snapshot | First 0.0.26 diagnostic |
| --- | --- |
| [Term1zz](https://github.com/Den1zzDev/Term1zz/tree/6d43a31f21a49e4e0d8cf82831a6e22f16717697) | Service wiring in a batatui entry point |
| [ichor](https://github.com/terror/ichor/tree/7e2d45b4808f40cb87e7e7a9bd92db3be0d152bb) | Service wiring in shell startup |
| [rook](https://github.com/raythurman2386/rook/tree/d55220a48ad11e24f86810600a21835a09a211b9) | Mutation through an immutable borrow in vendored verification code |
| [sennctl](https://github.com/binoverfl0w/sennctl/tree/79fbff24091af4099d9402fa5fcda4be7c28e1cc) | Mutation of a read parameter in UI code |

## What blocked comparison

Of 196 inconclusive cells, 146 involved lock references for a different toolchain, 41 lacked a cached dependency or receipt, six lacked a workspace directory and three remained unclassified. Refreshing dependency locks would change the input. We deliberately measured the checked-in state.

## Method

We selected 47 libraries and 53 programs from [Awesome Blood](https://github.com/neiii/awesome-blood), with root manifests and downloadable snapshots. We used a convenience sample with size and archive-type limits. Some authors account for multiple projects. The full sample and revisions are in [sources.tsv](../site/sources.tsv). Snapshots omit git metadata and submodules. The two batches shared an offline dependency cache partially populated with compiler-verified official packages from a subset of library lockfiles. This favors some dependencies. A clean machine may see different unknowns.

The scanner ran with filtered environment variables, separate compiler stores and network access denied by a local macOS sandbox. It invoked version discovery and check only. It did not build or execute third-party applications or tests. These restrictions belonged to the research environment. Canary itself does not provide that sandbox.

To repeat a transition, check out the linked commit in an isolated environment and run the following from the checkout root with trusted absolute paths. Use the same OS, prior dependency availability and archive layout when comparing results.

```sh
/path/to/canary json . "$BLOOD_025" "$BLOOD_026"
```

The [snapshot](../site/history/2026-12-29.jsonl) keeps project names, toolchain versions, elapsed times, categories, transitions and abbreviated rejection evidence. Local paths, error details and source excerpts were omitted for publication. Durations are observations from overlapping jobs, unsuitable for speed comparisons. No runtime compatibility claim is made.

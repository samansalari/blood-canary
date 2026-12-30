# Regression triage · 30 December 2026

[Combined report](../../site/triage/report.md) · [All groups](../../site/triage/report.json) · [Live trial pins](../../site/triage/live-trial.json) · [Reproduction](trim-end-view/README.md)

Of 3,753 projects in the live upgrade trial, **601** passed Blood 0.0.26 and were rejected by 0.0.27. **Zero** passed 0.0.27 and were rejected by 0.0.28. The second interval includes 172 unknown pairs. A project needs two conclusive checks to establish a change.

## What changed

These are [fixed revisions from the 0.0.28 measurement](https://github.com/samansalari/blood-canary/tree/9964116/site). Each row below covers two adjacent compiler pairs. Counts are events, so in longer matrices a project can contribute multiple events.

| Dataset | Projects | Pairs | Pass → fail | Fail → pass | At least one unknown | Regression groups |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Live trial](../../site/triage/live-trial.json) | 3,753 | 7,506 | 601 | 9 | 372 | 9 |
| [Live original](../../site/triage/live-original.json) | 3,753 | 7,506 | 244 | 7 | 3,287 | 3 |
| [Benchmark trial](../../site/triage/benchmark-trial.json) | 100 | 200 | 17 | 0 | 9 | 2 |
| [Benchmark original](../../site/triage/benchmark-original.json) | 100 | 200 | 5 | 0 | 103 | 1 |

Do not add the rows. All 244 original-lock regressions also occur in the live trial. The 17 benchmark trial regressions are present in the live trial at the same commits. A trial can expose an additional rejection by making dependencies available, and it can change which dependencies are checked.

## Real-project replay

We reran the representative of each live trial regression group and four additional projects with the production worker on Linux x86-64. Each run used a fresh checkout of its measured SHA and the 0.0.26, 0.0.27 and 0.0.28 release binaries. All **78** comparisons (13 revisions × 3 compilers × 2 modes) matched the published version, verdict, category and public evidence. Original and trial results can reuse a check. Timings were excluded.

The following observations describe the representative unless a wider count is specified. A single rule can describe several causes.

| Signature | Projects / owners | Pinned representative | What the replay showed |
| --- | ---: | --- | --- |
| `manifest-schema` | 527 / 412 | [AzrielTheHellrazor/bwatch @ b56d729](https://github.com/AzrielTheHellrazor/bwatch/tree/b56d72924893bb0b6543a37c627776be128a3476) | Root Grant missing its source field |
| `ownership` | 36 / 31 | [Bernardxu123/sudu @ 3408ea9](https://github.com/Bernardxu123/sudu/tree/3408ea986a9a6075620315358b2a96e7f0aa0e9b) | Implicit copy of an owned value |
| `service_wiring` | 24 / 20 | [sxndmxn/deadlock-build-sync @ 41ce292](https://github.com/sxndmxn/deadlock-build-sync/tree/41ce292b82999605f41efc78fa6680f1a40e2dd5) | Providing a layer in a non-entry function without its service |
| `non_exhaustive_match` | 4 / 3 | [amscotti/gb.blood @ 673dab1](https://github.com/amscotti/gb.blood/tree/673dab1c3811b60fb7e4421fb0da9710e8c9b081) | Missing Request arm in an MCP match |
| `trait_impl` | 3 / 3 | [one-raven/bloodtorch @ 22710ab](https://github.com/one-raven/bloodtorch/tree/22710ab971ea93f75f6a7e99496062d130b42a89) | Missing Clone implementation for a type parameter |
| `type_mismatch` | 3 / 3 | [ZeroSkere/blood-mcp @ 9aa9e52](https://github.com/ZeroSkere/blood-mcp/tree/9aa9e525c22918671510c5f347ddabf534290f9e) | MCP expects JsonObject where a Schema was supplied |
| `view_escapes` | 2 / 2 | [JUVOJustin/mail-body-structure @ 119c83c](https://github.com/JUVOJustin/mail-body-structure/tree/119c83c1ab08f667ea09f0123268a77548580109) | A view of a local string passed to a helper |
| `type_argument` | 1 / 1 | [Cameron-Lyons/heme @ dcd8222](https://github.com/Cameron-Lyons/heme/tree/dcd82229b65b3b4f91b266cf5c7f2bb1a3aa73cd) | An optional element lacks a Clone or Copy bound |
| `unhandled_failure` | 1 / 1 | [osmund-os/osmund-wm @ 651c8ed](https://github.com/osmund-os/osmund-wm/tree/651c8ed3ca364590188e984ab795819557e851a8) | The MCP reply call now raises an unhandled error |

Additional replays covered [0mar089/Bloodycord @ 4eb2244](https://github.com/0mar089/Bloodycord/tree/4eb2244ed9f7ae47c647069f9679f4fc3bdfd06b), [AhmetSIRIM/biopsy @ a78fb08](https://github.com/AhmetSIRIM/biopsy/tree/a78fb08d383b8ae4253c89fd7297ea95c803367d), [guizmaii-opensource/blood-aws @ 2500846](https://github.com/guizmaii-opensource/blood-aws/tree/2500846a8631ca11907d699066bf4c9fb592247f), [mizchi/blood_libs @ d0677dd](https://github.com/mizchi/blood_libs/tree/d0677dd1d2e676ea4598778d129eddac45e9be9c).

### Independent check of all 12 groups

A second worker run at [0fac984](https://github.com/samansalari/blood-canary/tree/0fac984) rechecked the nine regression representatives above and all three recovery representatives. The recovery pins were [c17r/hibp @ 20900f0](https://github.com/c17r/hibp/tree/20900f0dd2592715e224378df6ba63f2d5cfc281), [phren0logy/blood-avidity @ 097ae37](https://github.com/phren0logy/blood-avidity/tree/097ae37c7702836772c39ed7bd216b42b67fb956) and [JorgeDelgadillo/jd-portfolio @ fbdf52e](https://github.com/JorgeDelgadillo/jd-portfolio/tree/fbdf52ecf7ab56a0a6978813e28c57b7023b5462). All 36 compiler cells were present and all 72 comparisons across original locks and trial matched, including inconclusive results. The two runs share the nine regression representatives.

## Where to look first

- **Manifest migration.** The original diagnostics for all 527 manifest cases named the missing `Grant.source` field. [Blood’s 0.0.27 migration guide](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L22) explicitly requires it. The public rows omit the message. The engine therefore labels that pattern `migration-likely` and asks readers to confirm it.
- **Mixed service failures.** The 24 `service_wiring` events split into 22 capability checks involving TLS, a fork lifetime check and a non-entry provider check. The representative illustrates one cause. The broad group stays under review.
- **Ownership.** Three of the 36 rows without a rule pointed into dependencies. Two were the same dependency function. Project counts measure affected consumers, not unique defects.
- **Compiler candidate.** A [small independent program](trim-end-view/main.blood) reproduces `view_escapes` on 0.0.27 and 0.0.28. An explicitly owned control already fails on 0.0.26. The [change to mutated literals](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) is documented. The unresolved question is why a discarded clone is treated as escaping. The closest match is the clone case in [Blood #9347](https://github.com/anomalyco/blood/issues/9347). [Blood #3109](https://github.com/anomalyco/blood/issues/3109) also covers a helper that clones a slice. See the [draft follow-up](trim-end-view/comment.md) and [full diagnostic](trim-end-view/issue.md).
- **Other rule names.** The MCP changes and `Vec.filled` bounds are covered in the [upgrade guide](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md). None of these checks alone establishes a new compiler bug.

## Recheck

From the repository root, use [the manual operator guide](../AUTOMATION.md#regression-triage) for the read-only analysis. To rerun a single project, verify the revision in the current snapshot first. The project command uses the current pins and may select a different revision in a future snapshot.

```sh
python3 automation/manual.py project JUVOJustin/mail-body-structure
```

This last step uses Docker and may retrieve sources. The [standalone reduction](trim-end-view/README.md) needs only three local compiler installations.

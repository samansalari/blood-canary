# Regression triage

Verdict changes between adjacent compilers on one pinned commit per project, grouped by the compiler that changed the verdict and by what it reported. Written by `canary-triage` from the published rows. Regenerate it, do not edit it.

- A regression is a pass followed by a rejection on the same commit. A recovery is the reverse.
- A change into or out of unknown is neither. Those are counted under Inconclusive and nowhere else.
- Groups are ranked by distinct owners, then distinct projects: many repositories from one owner are one signal.
- A label is a hint from the row's category. It is not a finding about the compiler.
- Published evidence is the compiler's rule name only, so one group can hold several different diagnostics. Rerun the representative for the text.

| Label | Reading |
| --- | --- |
| `source-rejection` | At least one member was checked with the same source and lock on both compilers. A candidate compiler regression or an intended tightening: rerun the representative for the full diagnostic. |
| `source-or-dependency` | Every member had its lock regenerated for this compiler, so the rejected code may be in a package fetched at the new release, not in the project. |
| `manifest-rule` | The compiler refuses a manifest in the checkout at a stated position. Usually an intended rule change: read the release notes before reporting it. |
| `announced-rename` | The compiler names the replacement, so the change is announced. |

## live/trial

`site/live/trial.jsonl` · sha256 `3035efb45e5aa938913974a7c28255ced5acc9c9f459e249b31458ba2f3d2252` · 3753 projects

| Compilers | Regressions | Recoveries | Stable | Still rejected | Inconclusive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.0.26 → 0.0.27 | 601 | 9 | 2106 | 837 | 200 |
| 0.0.27 → 0.0.28 | 0 | 0 | 2116 | 1465 | 172 |

| ID | Change | Compilers | Category | Signature | Label | Owners | Projects | Lock refreshed | Representative | Check ms |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| `d4adc657da92` | regression | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 412 | 527 | 0 | [AzrielTheHellrazor/bwatch](https://github.com/AzrielTheHellrazor/bwatch/tree/b56d72924893bb0b6543a37c627776be128a3476) | 2951 |
| `05396ed2f442` | regression | 0.0.26 → 0.0.27 | ownership |  | `source-rejection` | 31 | 36 | 26 | [Bernardxu123/sudu](https://github.com/Bernardxu123/sudu/tree/3408ea986a9a6075620315358b2a96e7f0aa0e9b) | 1788 |
| `548530173619` | regression | 0.0.26 → 0.0.27 | service-wiring | `service_wiring` | `source-rejection` | 20 | 24 | 22 | [sxndmxn/deadlock-build-sync](https://github.com/sxndmxn/deadlock-build-sync/tree/41ce292b82999605f41efc78fa6680f1a40e2dd5) | 5468 |
| `5001c30c78d4` | regression | 0.0.26 → 0.0.27 | unclassified | `non_exhaustive_match` | `source-or-dependency` | 3 | 4 | 4 | [amscotti/gb.blood](https://github.com/amscotti/gb.blood/tree/673dab1c3811b60fb7e4421fb0da9710e8c9b081) | 4172 |
| `a4718e5f5947` | regression | 0.0.26 → 0.0.27 | unclassified | `trait_impl` | `source-or-dependency` | 3 | 3 | 3 | [one-raven/bloodtorch](https://github.com/one-raven/bloodtorch/tree/22710ab971ea93f75f6a7e99496062d130b42a89) | 5570 |
| `b312df48fde6` | regression | 0.0.26 → 0.0.27 | unclassified | `type_mismatch` | `source-or-dependency` | 3 | 3 | 3 | [ZeroSkere/blood-mcp](https://github.com/ZeroSkere/blood-mcp/tree/9aa9e525c22918671510c5f347ddabf534290f9e) | 4271 |
| `4b37352e16ec` | regression | 0.0.26 → 0.0.27 | ownership | `view_escapes` | `source-or-dependency` | 2 | 2 | 2 | [JUVOJustin/mail-body-structure](https://github.com/JUVOJustin/mail-body-structure/tree/119c83c1ab08f667ea09f0123268a77548580109) | 7769 |
| `3efd9dd5b479` | regression | 0.0.26 → 0.0.27 | unclassified | `type_argument` | `source-or-dependency` | 1 | 1 | 1 | [Cameron-Lyons/heme](https://github.com/Cameron-Lyons/heme/tree/dcd82229b65b3b4f91b266cf5c7f2bb1a3aa73cd) | 15749 |
| `16a175aa5eb0` | regression | 0.0.26 → 0.0.27 | unclassified | `unhandled_failure` | `source-or-dependency` | 1 | 1 | 1 | [osmund-os/osmund-wm](https://github.com/osmund-os/osmund-wm/tree/651c8ed3ca364590188e984ab795819557e851a8) | 4218 |
| `88a9af9bf43a` | recovery | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 5 | 6 | 0 | [c17r/hibp](https://github.com/c17r/hibp/tree/20900f0dd2592715e224378df6ba63f2d5cfc281) | 12779 |
| `7c83574ec0c2` | recovery | 0.0.26 → 0.0.27 | unresolved-symbol | `unbound_name` | `source-rejection` | 1 | 2 | 0 | [phren0logy/blood-avidity](https://github.com/phren0logy/blood-avidity/tree/097ae37c7702836772c39ed7bd216b42b67fb956) | 3258 |
| `b98df0899c90` | recovery | 0.0.26 → 0.0.27 | service-wiring | `service_wiring` | `source-rejection` | 1 | 1 | 0 | [JorgeDelgadillo/jd-portfolio](https://github.com/JorgeDelgadillo/jd-portfolio/tree/fbdf52ecf7ab56a0a6978813e28c57b7023b5462) | 2436 |

Inconclusive, not counted above:

| Compilers | Before | After | Reason for unknown | Checks |
| --- | --- | --- | --- | ---: |
| 0.0.26 → 0.0.27 | unknown | unknown | lock-pin | 9 |
| 0.0.26 → 0.0.27 | unknown | unknown | manifest-refused | 38 |
| 0.0.26 → 0.0.27 | unknown | unknown | member-not-official | 10 |
| 0.0.26 → 0.0.27 | unknown | unknown | member-patched | 6 |
| 0.0.26 → 0.0.27 | unknown | unknown | member-rejected | 5 |
| 0.0.26 → 0.0.27 | unknown | unknown | member-unpinned | 15 |
| 0.0.26 → 0.0.27 | unknown | unknown | member-unverified | 7 |
| 0.0.26 → 0.0.27 | unknown | unknown | mirror-host | 2 |
| 0.0.26 → 0.0.27 | unknown | unknown | mirror-unlocked | 6 |
| 0.0.26 → 0.0.27 | unknown | unknown | no-sources | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | official-package-missing | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | timeout | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | toolchain | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | worker-error | 4 |
| 0.0.26 → 0.0.27 | unknown | rejected | lock-pin | 4 |
| 0.0.26 → 0.0.27 | unknown | rejected | manifest-refused | 7 |
| 0.0.26 → 0.0.27 | unknown | rejected | member-not-official | 4 |
| 0.0.26 → 0.0.27 | unknown | rejected | member-unpinned | 1 |
| 0.0.26 → 0.0.27 | unknown | rejected | member-unverified | 1 |
| 0.0.26 → 0.0.27 | unknown | rejected | mirror-limit | 1 |
| 0.0.26 → 0.0.27 | unknown | rejected | mirror-ref-moved | 2 |
| 0.0.26 → 0.0.27 | unknown | rejected | no-sources | 1 |
| 0.0.26 → 0.0.27 | unknown | rejected | official-package-missing | 5 |
| 0.0.26 → 0.0.27 | unknown | rejected | offline-cache | 1 |
| 0.0.26 → 0.0.27 | unknown | pass | lock-pin | 1 |
| 0.0.26 → 0.0.27 | rejected | unknown | authority-approval | 14 |
| 0.0.26 → 0.0.27 | rejected | unknown | manifest-refused | 8 |
| 0.0.26 → 0.0.27 | pass | unknown | authority-approval | 27 |
| 0.0.26 → 0.0.27 | pass | unknown | manifest-refused | 16 |
| 0.0.26 → 0.0.27 | pass | unknown | mirror-unlocked | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | authority-approval | 41 |
| 0.0.27 → 0.0.28 | unknown | unknown | lock-pin | 9 |
| 0.0.27 → 0.0.28 | unknown | unknown | manifest-refused | 62 |
| 0.0.27 → 0.0.28 | unknown | unknown | member-not-official | 10 |
| 0.0.27 → 0.0.28 | unknown | unknown | member-patched | 6 |
| 0.0.27 → 0.0.28 | unknown | unknown | member-rejected | 5 |
| 0.0.27 → 0.0.28 | unknown | unknown | member-unpinned | 15 |
| 0.0.27 → 0.0.28 | unknown | unknown | member-unverified | 7 |
| 0.0.27 → 0.0.28 | unknown | unknown | mirror-host | 2 |
| 0.0.27 → 0.0.28 | unknown | unknown | mirror-unlocked | 7 |
| 0.0.27 → 0.0.28 | unknown | unknown | no-sources | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | official-package-missing | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | timeout | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | toolchain | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | worker-error | 4 |

## live/original

`site/live/original.jsonl` · sha256 `b247bac7936aade827443dd8d7906f8b0be1ec9c8d19aa2d75ca66053d4296d3` · 3753 projects

| Compilers | Regressions | Recoveries | Stable | Still rejected | Inconclusive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.0.26 → 0.0.27 | 244 | 7 | 1384 | 165 | 1953 |
| 0.0.27 → 0.0.28 | 0 | 0 | 1385 | 1034 | 1334 |

| ID | Change | Compilers | Category | Signature | Label | Owners | Projects | Lock refreshed | Representative | Check ms |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| `d4adc657da92` | regression | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 193 | 232 | 0 | [AzrielTheHellrazor/bwatch](https://github.com/AzrielTheHellrazor/bwatch/tree/b56d72924893bb0b6543a37c627776be128a3476) | 2951 |
| `05396ed2f442` | regression | 0.0.26 → 0.0.27 | ownership |  | `source-rejection` | 10 | 10 | 0 | [Bernardxu123/sudu](https://github.com/Bernardxu123/sudu/tree/3408ea986a9a6075620315358b2a96e7f0aa0e9b) | 1788 |
| `548530173619` | regression | 0.0.26 → 0.0.27 | service-wiring | `service_wiring` | `source-rejection` | 2 | 2 | 0 | [sxndmxn/deadlock-build-sync](https://github.com/sxndmxn/deadlock-build-sync/tree/41ce292b82999605f41efc78fa6680f1a40e2dd5) | 5468 |
| `88a9af9bf43a` | recovery | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 5 | 6 | 0 | [c17r/hibp](https://github.com/c17r/hibp/tree/20900f0dd2592715e224378df6ba63f2d5cfc281) | 12779 |
| `b98df0899c90` | recovery | 0.0.26 → 0.0.27 | service-wiring | `service_wiring` | `source-rejection` | 1 | 1 | 0 | [JorgeDelgadillo/jd-portfolio](https://github.com/JorgeDelgadillo/jd-portfolio/tree/fbdf52ecf7ab56a0a6978813e28c57b7023b5462) | 2436 |

Inconclusive, not counted above:

| Compilers | Before | After | Reason for unknown | Checks |
| --- | --- | --- | --- | ---: |
| 0.0.26 → 0.0.27 | unknown | unknown | dependency | 49 |
| 0.0.26 → 0.0.27 | unknown | unknown | lock-pin | 824 |
| 0.0.26 → 0.0.27 | unknown | unknown | missing-member | 43 |
| 0.0.26 → 0.0.27 | unknown | unknown | offline-cache | 14 |
| 0.0.26 → 0.0.27 | unknown | unknown | timeout | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | toolchain | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | worker-error | 4 |
| 0.0.26 → 0.0.27 | unknown | rejected | dependency | 7 |
| 0.0.26 → 0.0.27 | unknown | rejected | lock-pin | 605 |
| 0.0.26 → 0.0.27 | unknown | rejected | missing-member | 6 |
| 0.0.26 → 0.0.27 | unknown | rejected | offline-cache | 7 |
| 0.0.26 → 0.0.27 | unknown | pass | lock-pin | 9 |
| 0.0.26 → 0.0.27 | rejected | unknown | lock-pin | 6 |
| 0.0.26 → 0.0.27 | pass | unknown | lock-pin | 367 |
| 0.0.26 → 0.0.27 | pass | unknown | offline-cache | 10 |
| 0.0.27 → 0.0.28 | unknown | unknown | dependency | 49 |
| 0.0.27 → 0.0.28 | unknown | unknown | lock-pin | 1197 |
| 0.0.27 → 0.0.28 | unknown | unknown | missing-member | 43 |
| 0.0.27 → 0.0.28 | unknown | unknown | offline-cache | 24 |
| 0.0.27 → 0.0.28 | unknown | unknown | timeout | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | toolchain | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | worker-error | 4 |
| 0.0.27 → 0.0.28 | pass | unknown | lock-pin | 15 |

## benchmark/trial

`site/history/0.0.28-trial.jsonl` · sha256 `f72b4468722395242d89054652c3cd47411f3160d114395ae5604edf199c3dab` · 100 projects

| Compilers | Regressions | Recoveries | Stable | Still rejected | Inconclusive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.0.26 → 0.0.27 | 17 | 0 | 59 | 19 | 5 |
| 0.0.27 → 0.0.28 | 0 | 0 | 59 | 37 | 4 |

| ID | Change | Compilers | Category | Signature | Label | Owners | Projects | Lock refreshed | Representative | Check ms |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| `d4adc657da92` | regression | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 13 | 16 | 0 | [OneNoted/blood-lode](https://github.com/OneNoted/blood-lode/tree/b966b3094d71b58f399d867228cc0e5eed0e7f41) | 6116 |
| `548530173619` | regression | 0.0.26 → 0.0.27 | service-wiring | `service_wiring` | `source-or-dependency` | 1 | 1 | 1 | [infinitytmbots/mongo.blood](https://github.com/infinitytmbots/mongo.blood/tree/5a46bb70756787908fb8c202eae2ae34c50527b9) | 7042 |

Inconclusive, not counted above:

| Compilers | Before | After | Reason for unknown | Checks |
| --- | --- | --- | --- | ---: |
| 0.0.26 → 0.0.27 | unknown | rejected | official-package-missing | 1 |
| 0.0.26 → 0.0.27 | rejected | unknown | manifest-refused | 3 |
| 0.0.26 → 0.0.27 | pass | unknown | manifest-refused | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | manifest-refused | 4 |

## benchmark/original

`site/history/0.0.28.jsonl` · sha256 `75bb29abc119c7e6d5f6d30858fce9f17a8b71b0aab89083f09dc84c774a79de` · 100 projects

| Compilers | Regressions | Recoveries | Stable | Still rejected | Inconclusive |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.0.26 → 0.0.27 | 5 | 0 | 28 | 6 | 61 |
| 0.0.27 → 0.0.28 | 0 | 0 | 28 | 30 | 42 |

| ID | Change | Compilers | Category | Signature | Label | Owners | Projects | Lock refreshed | Representative | Check ms |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | --- | ---: |
| `d4adc657da92` | regression | 0.0.26 → 0.0.27 | manifest-schema |  | `manifest-rule` | 5 | 5 | 0 | [OneNoted/blood-lode](https://github.com/OneNoted/blood-lode/tree/b966b3094d71b58f399d867228cc0e5eed0e7f41) | 6116 |

Inconclusive, not counted above:

| Compilers | Before | After | Reason for unknown | Checks |
| --- | --- | --- | --- | ---: |
| 0.0.26 → 0.0.27 | unknown | unknown | lock-pin | 23 |
| 0.0.26 → 0.0.27 | unknown | unknown | missing-member | 1 |
| 0.0.26 → 0.0.27 | unknown | unknown | offline-cache | 1 |
| 0.0.26 → 0.0.27 | unknown | rejected | lock-pin | 18 |
| 0.0.26 → 0.0.27 | unknown | rejected | missing-member | 1 |
| 0.0.26 → 0.0.27 | pass | unknown | lock-pin | 17 |
| 0.0.27 → 0.0.28 | unknown | unknown | lock-pin | 40 |
| 0.0.27 → 0.0.28 | unknown | unknown | missing-member | 1 |
| 0.0.27 → 0.0.28 | unknown | unknown | offline-cache | 1 |

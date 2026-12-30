# Blood 0.0.26 · Upgrade trial audit

**299 of 300 cells returned a compiler verdict.** Of the 42 previously blocked checks, 27 passed, 14 were explicitly rejected and one still lacked a required dependency. All 258 previously conclusive verdicts stayed the same.

The [baseline](https://github.com/samansalari/blood-canary/blob/55de8b6d942b3493e74db2a1a172c1bf8665551b/site/history/0.0.26-trial.jsonl) and [rerun](https://github.com/samansalari/blood-canary/blob/46e60fdf1e86219f835a18df171a666f2d9193af/site/history/0.0.26-trial.jsonl) cover the same 100 revisions on Linux x86-64. Match each row by project, source SHA from sources.tsv, compiler version and mode. The change between runs is in the measurement process. The 14 newly visible rejections do not represent 14 newly introduced regressions.

| Trial outcome | [Baseline run](https://github.com/samansalari/blood-canary/actions/runs/52644754262) | [Verified rerun](https://github.com/samansalari/blood-canary/actions/runs/52654201312) |
| --- | ---: | ---: |
| Passed | 230 | 257 |
| Rejected | 28 | 42 |
| Inconclusive | 42 | 1 |

## All 42 previously inconclusive cells

| Repository | 0.0.24 | 0.0.25 | 0.0.26 |
| --- | --- | --- | --- |
| OxFrancesco/blotion | missing-member → fail | missing-member → fail | missing-member → fail |
| adonm/blood-font-raster | offline-cache → pass | offline-cache → pass | offline-cache → pass |
| adonm/blood-geo | lock-pin → pass | offline-cache → pass | lock-pin → pass |
| adonm/blood-web | worker-error → pass | worker-error → pass | worker-error → fail |
| adonm/duckblood | lock-pin → fail | lock-pin → fail | offline-cache → pass |
| adonm/vixen | lock-pin → pass | offline-cache → pass | lock-pin → official-package-missing |
| baronunread/blood-oath | lock-pin → pass | offline-cache → pass | lock-pin → fail |
| ferdousbhai/omashop | unclassified → fail | unclassified → fail | unclassified → fail |
| hlix-ai/bloody-agents | lock-pin → pass | offline-cache → pass | lock-pin → fail |
| infinitytmbots/mongo.blood | lock-pin → pass | lock-pin → pass | lock-pin → pass |
| lassenordahl/blood-earcut | lock-pin → pass | lock-pin → pass | offline-cache → pass |
| oieduardorabelo/openrouter-blood-sdk | lock-pin → pass | lock-pin → pass | lock-pin → pass |
| raythurman2386/muninn-vault-lint | lock-pin → pass | lock-pin → pass | offline-cache → pass |
| ryuzcorp/blade | missing-member → fail | missing-member → fail | missing-member → fail |

## Evidence and limits

- The Git subprocess used by Blood ignores caller-supplied Git rewrites. Canary now seeds the compiler's native Git mirror cache with reviewed objects and requests offline resolution. Blood validates its own receipts.
- [Blood Web replay](https://github.com/samansalari/blood-canary/actions/runs/52649710156) confirmed two long-running passes and a 0.0.26 dot-call rejection. Workers allow 420 seconds per check. Local checks default to 60 seconds.
- [Blotion](https://github.com/samansalari/blood-canary/actions/runs/52653188526) returned `view_escapes`. [Blade](https://github.com/samansalari/blood-canary/actions/runs/52653183778) returned `unbound_name`. Both trials required [workspace staging](AUTOMATION.md#reviewed-workspace-inputs). The original view preserves the missing members.
- Omashop's manifest contains an unsupported linker flag. This is an explicit rejection of the manifest.
- [Vixen's pinned app manifest](https://github.com/adonm/vixen/blob/1ec84dee0c247ed0196f3f0f6e9ca6948bb99e1d/app/package.blood#L27) requests `ui.inbox`. The 0.0.26 official workspace lacks that package. The [isolated replay](https://github.com/samansalari/blood-canary/actions/runs/52650295151) stops before a source verdict. Substituting a different package would change the experiment.

The original-lock run had **136 passes, 10 rejections and 154 inconclusive checks**. Use that view to assess the checked-in lock. Consult the [lock states](https://github.com/samansalari/blood-canary/blob/46e60fdf1e86219f835a18df171a666f2d9193af/site/history/0.0.26-locks.json) before drawing conclusions about the trial. Historical after-digests in the baseline were collected too late and cannot establish whether a lock changed.

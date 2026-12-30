# A discarded clone and `view_escapes`

**Status** · Reproduced on two platforms. Likely related to [Blood #3109](https://github.com/anomalyco/blood/issues/3109). No new issue proposed while that thread is open.

An upgrade trial of [JUVOJustin/mail-body-structure at 119c83c](https://github.com/JUVOJustin/mail-body-structure/blob/119c83c1ab08f667ea09f0123268a77548580109/pkg/mail/render_text.blood#L26) changed from accepted to rejected. The failure occurred when a view of a local string was passed to a helper. The original lock blocked the newer compilers. Only the trial reproduced this diagnostic.

[main.blood](main.blood) is an independent nine-line example. The helper clones its argument and declares an empty set of result origins. The caller discards the result in the same statement. The checker reports that the view outlives its owner.

## Replay

Run with paths to the official releases in order. The script copies just the package and source into a temporary directory per case and checks the exit status and diagnostic.

```sh
sh check.sh /path/to/0.0.26/blood /path/to/0.0.27/blood /path/to/0.0.28/blood
```

Each rejection below is `[access] rejected view_escapes`. The macOS arm64 and Linux x86_64 results agree.

| Input to the helper | 0.0.26 | 0.0.27 | 0.0.28 |
| --- | --- | --- | --- |
| View after appending text | Pass | Reject | Reject |
| View of an unmodified literal | Pass | Pass | Pass |
| View after appending an empty string | Pass | Reject | Reject |
| View of a string initialized with `.clone()` | Reject | Reject | Reject |
| Whole string after appending text | Pass | Pass | Pass |

The [0.0.27 upgrade guide](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) documents the change in ownership of mutated literals. The explicitly owned control reproduces even on 0.0.26. The release boundary therefore dates the change in this example’s verdict, not the onset of the underlying behavior.

## Upstream follow-up

[Blood’s contribution guide](https://github.com/anomalyco/blood/blob/v0.0.28/CONTRIBUTING.md) asks for a short follow-up when an existing report has new evidence. [Draft comment for #3109](comment.md) includes the version boundary and both platforms. [Compiler issue draft](issue.md) preserves the full output in case maintainers want this tracked separately. Check the thread and the latest release again before posting.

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

## Independent check and three more controls

Added by Claude on 30 December 2026. Linux x86_64, Ubuntu 24.04 container, no network, the release builds `9278c48e`, `b574eb11` and `de7e0ab5`.

`sh check.sh` with those three binaries exits 0: all fifteen cases match the table above.

Three more programs, `blood check`. The caller is `pub fn run() -> u64 { let line = ""; line.push("x "); copy(line.trim_end_view()).len() }` unless stated:

| Change | 0.0.26 | 0.0.27 | 0.0.28 |
| --- | --- | --- | --- |
| Helper takes a view: `fn copy(s: view str) -> str { s.to_owned() }` | Pass | Pass | Pass |
| Helper never clones: `let out = ""; out.push(s); out` | Pass | Pass | Pass |
| The string is a parameter, no local: `pub fn run(line: str) -> u64 { copy(line.trim_end_view()).len() }` | Reject | Reject | Reject |

So the refusal follows `.clone()` on a `str` parameter in the helper. It does not need a discarded result, `from {}` or a local.

Closer existing reports than #3109, both open on 30 December 2026:

- [Blood #9347](https://github.com/anomalyco/blood/issues/9347) is this shape with a slice argument. A comment there from 28 December gives the cause as "a `.clone()` of a `str` parameter was taken as keeping the parameter".
- [Blood #1610](https://github.com/anomalyco/blood/issues/1610) is the same refusal for a named `view str`, labelled P1.

The 0.0.27 change that moves the first row of the table above is upstream commit `2792baec` ("settle mutated static owning locals as owned", marked `Breaking:`). No commit was bisected by building, and `dev` was not tested.

If a comment is posted, #9347 fits better than #3109. Post one comment, not both.

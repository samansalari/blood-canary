# A discarded clone and `view_escapes`

**Status** · Reproduced on two platforms. The closest match is the clone example in [Blood #9347](https://github.com/anomalyco/blood/issues/9347). This is a reproduction for an existing report.

An upgrade trial of [JUVOJustin/mail-body-structure at 119c83c](https://github.com/JUVOJustin/mail-body-structure/blob/119c83c1ab08f667ea09f0123268a77548580109/pkg/mail/render_text.blood#L26) changed from accepted to rejected. The failure occurred when a view of a local string was passed to a helper. The original lock blocked the newer compilers. Only the trial reproduced this diagnostic.

[main.blood](main.blood) is an independent nine-line example. The helper clones its argument and declares an empty set of result origins. The caller discards the result in the same statement. The checker reports that the view outlives its owner.

## Replay

Run with paths to the official releases in order. The script checks 11 programs per compiler, each in its own temporary directory with an isolated Blood store. It checks the exit code and requires the expected diagnostic for every refusal.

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

The [0.0.27 upgrade guide](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) documents the change in ownership of mutated literals. The explicitly owned control reproduces even on 0.0.26. The release boundary dates the change in this example’s verdict. The underlying behavior predates it.

## Independent controls

Claude tested three additional cases on Ubuntu 24.04 x86-64. The expanded [script](check.sh) pairs each helper with two callers. All six combinations use the result and omit the explicit `from {}` clause.

```blood
pub fn run() -> u64 {
    let line = ""
    line.push("x ")
    copy(line.trim_end_view()).len()
}
```

The parameter variant takes `line: str` as the input to `run` and skips the initialization and push. Both callers use the same expression.

| Caller | Helper | 0.0.26 | 0.0.27 | 0.0.28 |
| --- | --- | --- | --- | --- |
| Local | Clone | Pass | Reject | Reject |
| Local | View | Pass | Pass | Pass |
| Local | Append | Pass | Pass | Pass |
| Parameter | Clone | Reject | Reject | Reject |
| Parameter | View | Pass | Pass | Pass |
| Parameter | Append | Pass | Pass | Pass |

- **Clone** returns `s.clone()` from a helper taking `s: str`.
- **View** returns `s.to_owned()` from a helper taking `s: view str`.
- **Append** takes `s: str`, appends it to a fresh string and returns that string.

The clone case also fails when the caller uses the result, omits the origin clause and takes its input as a parameter. The append case isolates a difference in the helper body without changing its signature. These tests narrow down the trigger. They do not identify the internal compiler cause.

## Upstream follow-up

- [Blood #9347](https://github.com/anomalyco/blood/issues/9347) reports a similar refusal when a helper clones a string argument derived from a slice. A [contributor’s analysis](https://github.com/anomalyco/blood/issues/9347#issuecomment-8142985537) proposes an explanation for that case. The same thread discusses a separate `replace` case.
- [Blood #1610](https://github.com/anomalyco/blood/issues/1610) covers a named view and [#3109](https://github.com/anomalyco/blood/issues/3109) covers a slice passed to a cloning helper.
- [Upstream commit 2792baec](https://github.com/anomalyco/blood/commit/2792baec96500f04ce9c126bdb3f075e8d5c837d) documents the change to ownership of mutated literals. We tested release binaries. We did not bisect the compiler or build `dev`.

[Blood’s contribution guide](https://github.com/anomalyco/blood/blob/v0.0.28/CONTRIBUTING.md) asks for a short follow-up when an existing report has new evidence. The [draft comment for #9347](comment.md) includes the version boundary and both platforms. The [compiler issue draft](issue.md) preserves the full output in case maintainers want this tracked separately. Check the thread and latest release before posting.

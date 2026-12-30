# [compiler] Discarded clone of a mutated string’s trim_end_view() reports view_escapes

**Version**

macOS arm64

```text
blood 0.0.26 (#26b18274, store vintage #33f2e756)
blood 0.0.27 (#fcb6d629, store vintage #b6a0044a)
blood 0.0.28 (#43475fb3, store vintage #b6a0044a)
```

Linux x86_64

```text
blood 0.0.26 (#9278c48e, store vintage #33f2e756)
blood 0.0.27 (#b574eb11, store vintage #b6a0044a)
blood 0.0.28 (#de7e0ab5, store vintage #b6a0044a)
```

**Platform**

macOS 27.2.1 arm64 and Linux x86_64 (Debian Bookworm container on an arm64 host). Official release binaries, fresh package per version.

**Minimal reproduction**

In an empty directory, save `package.blood`

```blood
Package {
    name: "repro"
    version: "0.1.0"
    entry: "repro.main"
}
```

Then save `main.blood`

```blood
namespace repro

fn copy(s: str) -> str from {} { s.clone() }

pub fn main() {
    let line = ""
    line.push("x ")
    let _ = copy(line.trim_end_view())
}
```

**Command**

```sh
blood check
```

**Expected vs actual**

Expected the check to succeed. The helper returns a clone, declares an empty set of result origins, and its caller discards the result before the local goes out of scope. [Ownership rule 11](https://github.com/anomalyco/blood/blob/v0.0.28/docs/features/ownership-spec.md#11-a-returned-view-stays-tied-to-its-source) describes a cloned string as owned.

0.0.26 prints `ok: check` and exits 0. Both 0.0.27 and 0.0.28 exit 1 with the same diagnostic.

```text
[access] rejected view_escapes: borrowed view (borrowed at expr 8) (repro:repro.main) at main.blood:8:13 (expr 7)
 --> main.blood:8:13
  |
8 |     let _ = copy(line.trim_end_view())
 at main.blood:8:18 (expr 8): borrows `line` here
 --> main.blood:8:18
  |
8 |     let _ = copy(line.trim_end_view())
  hint: the view borrows local `line` past its scope: keep an owned copy (`.to_owned()` on a `view`, `.to_vec()` on a `[T]` slice, or `.clone()` on a `str` slice or borrowed value; a local cannot escape via `from`), or `move` `line` if it is owned
error: 1 definition(s) refused
```

An immutable `let line = "x "` passes in all three versions. Adding just `line.push("")` makes it fail starting in 0.0.27. Passing `line` directly also passes on all three. Starting with `let line = "x ".clone()` instead fails even on 0.0.26.

The [0.0.27 migration guide](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) explains why a mutated string becomes owned. The question is why passing a view of that owner to a cloning helper counts as an escape when the result is discarded. This appears related to the clone case in [#9347](https://github.com/anomalyco/blood/issues/9347) and to [#3109](https://github.com/anomalyco/blood/issues/3109).

**Kind**

Rejected code that should be accepted, or a misleading diagnostic.

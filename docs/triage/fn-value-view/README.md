# `view_escapes` on a call through a function value

Status: **not a new bug.** This is more evidence for [anomalyco/blood#1955](https://github.com/anomalyco/blood/issues/1955) (open, `P1`), found from the second member of triage group `4b37352e16ec`. Nothing was sent upstream.

## What happens

A `str` returned by a call through a local `fn` value is treated as borrowing the argument, even when the function ignores it. Storing that result in an array or `Vec` is refused with `view_escapes`. The same body called as a named function is accepted.

`main.blood` is the whole program. `sh check.sh BLOOD_0.0.26 BLOOD_0.0.27 BLOOD_0.0.28` runs it and four controls.

| Case | 0.0.26 `#9278c48e` | 0.0.27 `#b574eb11` | 0.0.28 `#de7e0ab5` |
| --- | --- | --- | --- |
| `repro`: mutated local passed to a `fn` value, result kept in an array | accepted | `view_escapes` | `view_escapes` |
| `named`: same body as a named function, called directly | accepted | accepted | accepted |
| `literal`: the local is an unmutated literal | accepted | accepted | accepted |
| `clone-result`: `wrap(own).clone()` | accepted | accepted | accepted |
| `owned`: the local is `"a".clone()` | `view_escapes` | `view_escapes` | `view_escapes` |

Linux x86-64, `blood check`, offline, a fresh `BLOOD_DB` per case.

## Why the boundary is 0.0.27

The `owned` control fails on 0.0.26 too, so 0.0.27 did not introduce the refusal. The [0.0.27 upgrade note on mutated literals](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) makes a mutated string local owned. Code that 0.0.26 accepted because the local was still a constant now reaches the older refusal. [trim-end-view](../trim-end-view/README.md) crosses the same boundary for the same reason.

## Where it came from

[aayushbtw/solstice @ 3c048e6](https://github.com/aayushbtw/solstice/blob/3c048e61662621cd085ef768f2e4a1b2231b4bf8/word/labels_tests.blood#L218), `word/labels_tests.blood:218`: `for props in [choice(own), level, ...]`. The published row and a replay of the pinned commit both give pass on 0.0.26 and `view_escapes` on 0.0.27 and 0.0.28.

The engine labels this group `lock-changed`, because both members regenerated a lock in the upgrade trial. Until the label rule changed on 31 December 2026 it read `compiler-candidate` and pointed at #9347. That hint fits the representative (JUVOJustin/mail-body-structure). This member is the #1955 shape instead. Neither reproduction in this folder has a dependency, so neither refusal needs a changed lock.

## How it differs from #1955

- #1955 uses a `mut bool` argument and says the indirect call passes when the parameter is read-only. Here the parameter is a read-only `str`.
- #1955 returns the result. Here it is kept in an array (`let kept = wrap(own); [kept]` and `Vec.push` are refused the same way).
- A closure literal and a named function assigned to a `fn(str) -> str` local behave the same. A closure passed straight to a function parameter is accepted.

## Draft comment for #1955, not sent

> This also reproduces on 0.0.27 and 0.0.28 with a read-only `str` parameter. In a new package named `repro`, this is the entire `main.blood`.
>
> ```blood
> namespace repro
>
> pub fn main() {
>     let wrap: fn(str) -> str = { inner => "x" }
>     let own = ""
>     own.push("a")
>     let xs = [wrap(own)]
>     let _ = xs.len()
> }
> ```
>
> `blood check` gives `[access] rejected view_escapes: borrowed view (borrowed at expr 11) (repro:repro.main) at main.blood:7:14`. Declaring `fn wrap(inner: str) -> str { "x" }` and calling it directly passes. 0.0.26 accepts the program above, but refuses it once `own` is `"a".clone()`, so the 0.0.27 change to mutated literals only made it reachable.

## Not checked

Upstream's development head, and platforms other than Linux x86-64.

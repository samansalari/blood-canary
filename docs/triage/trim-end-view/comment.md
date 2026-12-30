I can reproduce the `name.clone()` part of this report with `trim_end_view()` and a discarded result. In a new package named `repro`, this is the entire `main.blood`.

```blood
namespace repro

fn copy(s: str) -> str from {} { s.clone() }

pub fn main() {
    let line = ""
    line.push("x ")
    let _ = copy(line.trim_end_view())
}
```

On macOS 27.2.1 arm64, `blood check` passes on 0.0.26 (`26b18274`). Both 0.0.27 (`fcb6d629`) and 0.0.28 (`43475fb3`) reject the call at 8:13 with `[access] rejected view_escapes`. Linux x86_64 (Debian Bookworm container, builds `9278c48e`, `b574eb11`, `de7e0ab5`) gives identical results. I expected the clone to own its contents.

Starting with `let line = "x "` and omitting the push passes on all three. Even an empty `line.push("")` brings the rejection back on 0.0.27 and 0.0.28. Starting with `let line = "x ".clone()` and no push fails on all three. The [change to mutated literals](https://github.com/anomalyco/blood/blob/v0.0.27/releases/pending/v0.0.27.upgrade.md#L61) may have exposed an existing case here.

I also get the same version boundary when the caller uses the returned length and the helper omits `from {}`. Keeping the helper’s `str` signature and returning a fresh string populated with `out.push(s)` passes on all three versions.

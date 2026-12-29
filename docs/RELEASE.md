# Blood Canary 1.0.0

Run one checkout through multiple Blood compilers and see exactly where acceptance changed. Four regressions in our sample of 100 repositories repeated with fresh stores. Only 33 repositories produced a verdict for every version. The other 67 show why a compatibility tool needs an explicit unknown state.

- Check up to 16 local compilers in order with two concurrent checks per pair.
- Discover projects, reuse compiler stores, export JSONL and filter a static dashboard.
- Preview official migrations, rewrite a separate copy and check it with the target compiler.
- Compare public signatures and locked dependency revisions between two trees.
- Use the composite GitHub Action, SVG badge or a read-only MCP report.

See the [field report](https://github.com/samansalari/blood-canary/blob/v1.0.0/docs/FIELD-REPORT.md) for pinned sources and caveats. Verified on macOS ARM64 and Ubuntu 24.04 x86-64. [Explore the dashboard](https://samansalari.github.io/blood-canary/). This release targets local development with trusted inputs.

Download the binary for your platform and verify it against SHA256SUMS.txt. Binaries are unsigned. Supply local Blood toolchains separately. See the [installation guide](https://github.com/samansalari/blood-canary/tree/v1.0.0#install).

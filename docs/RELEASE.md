# Blood Canary 1.0.0

Run one checkout through multiple Blood compilers and see exactly where acceptance changed. Four regressions in our sample of 100 repositories repeated with fresh stores. Only 33 repositories produced a verdict for every version. The other 67 show why a compatibility tool needs an explicit unknown state.

- Check up to 16 local compilers in order with two concurrent checks per pair.
- Discover projects, reuse compiler stores, export JSONL and filter a static dashboard.
- Preview official migrations, rewrite a separate copy and check it with the target compiler.
- Compare public signatures and locked dependency revisions between two trees.
- Use the composite GitHub Action, SVG badge or a read-only MCP report.

See the [field report](FIELD-REPORT.md) for pinned sources and caveats. Local verification covers macOS ARM64. Linux CI and Pages require a run on GitHub. This release targets local development with trusted inputs.

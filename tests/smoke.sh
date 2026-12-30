#!/bin/sh
# Run with a built canary and two trusted, absolute compiler paths.
set -eu
old=${1:?0.0.25 compiler}
new=${2:?0.0.26 compiler}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
project="$tmp/rename fixture"
mkdir "$project"
printf 'Package { name: "probe" }\n' > "$project/package.blood"
printf 'namespace probe\n\npub fn advise(x: std.sys.FileAdvice) -> std.sys.FileAdvice { x }\n' > "$project/probe.blood"
cp "$project/probe.blood" "$tmp/original"
./canary discover "$tmp" | grep -q 'rename fixture'
rc=0
./canary json "$project" "$old" "$new" > "$tmp/report.json" || rc=$?
test "$rc" = 1
grep -q '"transitions":\["regression"\]' "$tmp/report.json"
grep -q '"category":"api-rename"' "$tmp/report.json"
./canary preview "$project" "$old" "$new" > "$tmp/preview"
grep -q '^+pub fn advise(x: std.sys.AccessAdvice)' "$tmp/preview"
cmp "$tmp/original" "$project/probe.blood"
sed 's/FileAdvice/AccessAdvice/g' "$tmp/original" > "$project/probe.blood"
./canary check "$project" "$new" | grep -q '0.0.26  pass'
rc=0
./canary json "$project" "$tmp/missing" "$new" > "$tmp/missing.json" || rc=$?
test "$rc" = 2
grep -q '"inconclusive"' "$tmp/missing.json"
./canary mcp "$tmp/report.json" > "$tmp/responses" <<'RPC'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"tools/list"}
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"canary_report","arguments":{}}}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"canary_report","arguments":{"path":"x"}}}
RPC
test "$(wc -l < "$tmp/responses")" -eq 4
grep -q 'protocolVersion' "$tmp/responses"
grep -q 'canary_report' "$tmp/responses"
grep -q 'api-rename' "$tmp/responses"
grep -q 'Expected no arguments' "$tmp/responses"
mkdir "$tmp/b"
cp "$project/package.blood" "$project/probe.blood" "$tmp/b/"
./canary scan "$tmp" "$new" > "$tmp/results"
test "$(wc -l < "$tmp/results")" -eq 2
echo "PASS discovery, regression, preview, unchanged source, repair, missing toolchain, MCP"
./canary dashboard "$tmp/results" > "$tmp/index.html"
grep -q 'All 2' "$tmp/index.html"
./canary badge "$tmp/report.json" | grep -q 'rejected'
./canary plan "$tmp/report.json" | grep -q 'Preview the target'
cp "$tmp/original" "$project/probe.blood"
./canary migrate "$project" "$old" "$new" "$tmp/fixed" > "$tmp/migration"
cmp "$tmp/original" "$project/probe.blood"
grep -q 'AccessAdvice' "$tmp/fixed/probe.blood"
if ./canary migrate "$project" "$old" "$new" "$tmp/fixed"; then exit 1; fi
if ./canary migrate "$project" "$old" "$new" "$project/child"; then exit 1; fi
./canary diff "$tmp/fixed" "$tmp/b" "$new" | grep -q '^\[\]$'
echo 'pub fn extra() -> u64 { 1 }' >> "$tmp/b/probe.blood"
./canary diff "$tmp/fixed" "$tmp/b" "$new" | grep -q 'added api probe.extra'
export CANARY_CACHE="$tmp/cache"
./canary check "$tmp/b" "$new" > "$tmp/first"
./canary check "$tmp/b" "$new" > "$tmp/second"
test -d "$CANARY_CACHE"
echo 'pub fn broken() -> u64 { unknown_name }' >> "$tmp/b/probe.blood"
rc=0
./canary json "$tmp/b" "$new" > "$tmp/changed" || rc=$?
test "$rc" = 1
grep -q 'unresolved-symbol' "$tmp/changed"
echo 'PASS dashboard, badge, plan, migration, diff and cache invalidation'

# Known cache directory from Blood 0.0.25, independent of the implementation.
test "$(./canary mirror-key https://github.com/adonm/blood-data.git)" = 73b6e65035ae984377f9e3f5be458c2f0fd01bed0c1e4a98dce1cf5935d9db2a
echo "PASS native mirror key"

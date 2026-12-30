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
# A stand-in compiler: identifies itself, then stalls or is killed during the check.
cat > "$tmp/stall" <<'FAKE'
#!/bin/sh
for a in "$@"; do [ "$a" = --version ] && { echo "blood 9.9.9"; exit 0; }; done
[ -z "${STALL_KILL:-}" ] || kill -9 $$
sleep 30
FAKE
chmod +x "$tmp/stall"
rc=0
CANARY_TIMEOUT=10 ./canary json "$project" "$tmp/stall" > "$tmp/slow.json" || rc=$?
test "$rc" = 2
grep -q '"version":"9.9.9","verdict":"error","category":"timeout"' "$tmp/slow.json"
rc=0
STALL_KILL=1 ./canary json "$project" "$tmp/stall" > "$tmp/killed.json" || rc=$?
test "$rc" = 2
grep -q '"version":"9.9.9","verdict":"error","category":"resource"' "$tmp/killed.json"
# The compiler refuses this manifest outright, which is a verdict about the checkout.
mkdir "$tmp/linker"
printf 'Package {\n    name: "linker"\n    ffi: .Some { value: Ffi { common: Link { ld_flags: ["-Wl,-rpath,vendor/lib"] } } }\n}\n' > "$tmp/linker/package.blood"
printf 'namespace linker\n\npub fn one() -> u64 { 1 }\n' > "$tmp/linker/linker.blood"
rc=0
./canary json "$tmp/linker" "$old" "$new" > "$tmp/linker.json" || rc=$?
test "$rc" = 1
test "$(grep -o '"verdict":"fail","category":"manifest-flags"' "$tmp/linker.json" | wc -l)" -eq 2
echo 'PASS timeout, killed compiler and refused manifest keep identity and the right verdict'
# A located refusal of the checkout's own manifest is a verdict. What the checkout lacks is reported as data.
mkdir -p "$tmp/ws/app"
printf 'Workspace {\n    members: ["app", "pkg/abi"]\n    toolchain: "0.0.26"\n    bogus: 1\n}\n' > "$tmp/ws/workspace.blood"
printf 'Package {\n    name: "app"\n}\n' > "$tmp/ws/app/package.blood"
printf 'namespace app\n\npub fn one() -> u64 { 1 }\n' > "$tmp/ws/app/app.blood"
rc=0
./canary json "$tmp/ws" "$old" "$new" > "$tmp/ws.json" || rc=$?
test "$rc" = 1
test "$(grep -o '"verdict":"fail","category":"manifest-schema"' "$tmp/ws.json" | wc -l)" -eq 2
test "$(./canary inputs "$tmp/ws")" = '{"schema":1,"mirrors":[],"incomplete":false,"toolchain":"0.0.26","absent":["pkg/abi"],"patches":false}'
# Badges come from published rows and only for plain owner/repository names.
head -n 3 site/live/trial.jsonl > "$tmp/rows.jsonl"
test "$(./canary badges "$tmp/rows.jsonl" "$tmp/badge" "upgrade trial")" = '3 badges'
test "$(find "$tmp/badge" -name '*.svg' | wc -l)" -eq 3
grep -rq 'upgrade trial: \(pass\|rejected\|unknown\)"' "$tmp/badge"
rc=0
./canary badges "$tmp/ws.json" "$tmp/badge" 2> /dev/null || rc=$?
test "$rc" = 2
echo 'PASS refused manifest, declared inputs and compatibility badges'
# Triage reads measured rows, raw or published, and never counts an unknown as a regression.
if [ -x ./canary-triage ]; then
    printf '%s\n' "$(cat "$tmp/report.json")" "$(cat "$tmp/missing.json")" > "$tmp/local.jsonl"
    ./canary-triage "$tmp/triage" local "$tmp/local.jsonl" published site/live/trial.jsonl > "$tmp/triage.out"
    test "$(head -n 1 "$tmp/triage.out")" = 'local: 2 projects, 1 regressions, 0 recoveries, 1 inconclusive, 1 groups'
    grep -q '"label": "announced-rename"' "$tmp/triage/report.json"
    grep -q '| regression | 0.0.25 → 0.0.26 | api-rename |' "$tmp/triage/report.md"
    rc=0
    ./canary-triage "$tmp/triage" local "$tmp/responses" 2> /dev/null || rc=$?
    test "$rc" = 2
    echo 'PASS triage of raw and published rows'
fi

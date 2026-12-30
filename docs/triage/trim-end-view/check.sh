#!/bin/sh
# Assert the historical diagnostic and the controls against three local binaries.
set -eu
if [ "$#" -ne 3 ]; then
    echo 'usage: sh check.sh /path/to/0.0.26/blood /path/to/0.0.27/blood /path/to/0.0.28/blood' >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
trap 'exit 1' HUP INT TERM
export BLOOD_TOOLCHAIN=local BLOOD_TOOLCHAIN_AUTO=0
# Keep the helper and the caller independent. The clone baseline uses its
# result and omits the explicit origin clause from the nine-line repro.
control_source() {
    echo 'namespace repro'
    case "$1" in
        *-clone) echo 'fn copy(s: str) -> str { s.clone() }' ;;
        *-view) echo 'fn copy(s: view str) -> str { s.to_owned() }' ;;
        *-append)
            cat <<'BLOOD'
fn copy(s: str) -> str {
    let out = ""
    out.push(s)
    out
}
BLOOD
            ;;
        *) return 2 ;;
    esac
    case "$1" in
        local-*)
            cat <<'BLOOD'
pub fn run() -> u64 {
    let line = ""
    line.push("x ")
BLOOD
            ;;
        param-*) echo 'pub fn run(line: str) -> u64 {' ;;
        *) return 2 ;;
    esac
    cat <<'BLOOD'
    copy(line.trim_end_view()).len()
}
pub fn main() {}
BLOOD
}

for v in 0.0.26 0.0.27 0.0.28; do
    bin=$1
    shift
    case "$bin" in /*) ;; *) bin=$PWD/$bin ;; esac
    revision=$("$bin" --version)
    echo "$revision"
    case "$revision" in "blood $v "*) ;; *) echo "Expected $v" >&2; exit 2 ;; esac
    for test in repro literal empty-push owner plain \
                local-clone local-view local-append param-clone param-view param-append; do
        dir="$tmp/$v-$test"
        mkdir "$dir"
        cp "$here/package.blood" "$dir"
        src="$here/main.blood"
        case "$test" in
            repro) cat "$src" ;;
            local-*|param-*) control_source "$test" ;;
            literal) sed 's/let line = ""/let line = "x "/; /line.push/d' "$src" ;;
            empty-push) sed 's/let line = ""/let line = "x "/; s/line.push("x ")/line.push("")/' "$src" ;;
            owner) sed 's/let line = ""/let line = "x ".clone()/; /line.push/d' "$src" ;;
            plain) sed 's/line.trim_end_view()/line/' "$src" ;;
        esac > "$dir/main.blood"
        expected=0
        case "$test-$v" in
            owner-*|param-clone-*|repro-0.0.2[78]|empty-push-0.0.2[78]|local-clone-0.0.2[78]) expected=1 ;;
        esac
        status=0
        (cd "$dir" && BLOOD_DB="$tmp/store-$v-$test" "$bin" check) > "$dir/result" 2>&1 || status=$?
        printf '  %-12s exit %s\n' "$test" "$status"
        if [ "$status" != "$expected" ] ||
            { [ "$status" = 1 ] && ! grep -Fq '[access] rejected view_escapes:' "$dir/result"; } ||
            { [ "$status" = 0 ] && ! grep -Fxq 'ok: check' "$dir/result"; }; then
            cat "$dir/result" >&2
            exit 1
        fi
        if [ "$test" = repro ]; then cat "$dir/result"; fi
    done
done

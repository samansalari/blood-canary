#!/bin/sh
# Assert the fn-value diagnostic and its controls against three local binaries.
set -eu
if [ "$#" -ne 3 ]; then
    echo 'usage: sh check.sh /path/to/0.0.26/blood /path/to/0.0.27/blood /path/to/0.0.28/blood' >&2
    exit 2
fi
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for v in 0.0.26 0.0.27 0.0.28; do
    bin=$1
    shift
    "$bin" --version
    for test in repro named literal clone-result owned; do
        dir="$tmp/$v-$test"
        mkdir "$dir"
        cp "$here/package.blood" "$dir"
        src="$here/main.blood"
        case "$test" in
            repro) cat "$src" ;;
            # The same body as a named function, called directly.
            named) printf '%s\n' 'namespace repro' '' 'fn wrap(inner: str) -> str { "x" }' '' 'pub fn main() {' \
                '    let own = ""' '    own.push("a")' '    let xs = [wrap(own)]' '    let _ = xs.len()' '}' ;;
            # An unmutated literal stays a constant, so nothing is borrowed.
            literal) sed 's/let own = ""/let own = "a"/; /own.push/d' "$src" ;;
            clone-result) sed 's/\[wrap(own)\]/[wrap(own).clone()]/' "$src" ;;
            # An explicitly owned argument: refused before 0.0.27 as well.
            owned) sed 's/let own = ""/let own = "a".clone()/; /own.push/d' "$src" ;;
        esac > "$dir/main.blood"
        expected=0
        case "$test-$v" in
            owned-*|repro-0.0.2[78]) expected=1 ;;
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
echo 'all 15 cases as expected'

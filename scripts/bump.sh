#!/bin/sh
set -eu

usage() {
    echo "Usage: scripts/bump.sh -x|-xy|-xyz" >&2
    echo "  -x    bump major and reset minor/patch" >&2
    echo "  -xy   bump minor and reset patch" >&2
    echo "  -xyz  bump patch" >&2
}

if [ "$#" -ne 1 ]; then
    usage
    exit 2
fi

case "$1" in
    -x|-xy|-xyz) ;;
    *)
        usage
        exit 2
        ;;
esac

root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)

result=$(python3 - "$root" "$1" <<'PY'
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
part = sys.argv[2]
cargo_toml = root / "Cargo.toml"
cargo_lock = root / "Cargo.lock"

manifest = cargo_toml.read_text()
manifest_pattern = re.compile(
    r'(?ms)^(\[package\]\n(?:(?!^\[).)*?^version\s*=\s*")([0-9]+)\.([0-9]+)\.([0-9]+)("\s*(?:#.*)?$)'
)
match = manifest_pattern.search(manifest)
if not match:
    raise SystemExit("error: Cargo.toml [package] must contain a numeric X.Y.Z version")

major, minor, patch = map(int, match.group(2, 3, 4))
old = f"{major}.{minor}.{patch}"
if part == "-x":
    major, minor, patch = major + 1, 0, 0
elif part == "-xy":
    minor, patch = minor + 1, 0
else:
    patch += 1
new = f"{major}.{minor}.{patch}"

lock = cargo_lock.read_text()
lock_pattern = re.compile(
    r'(?ms)^(\[\[package\]\]\n(?:(?!^\[\[package\]\]).)*?^name\s*=\s*"caur"\s*$'
    r'(?:(?!^\[\[package\]\]).)*?^version\s*=\s*")'
    + re.escape(old)
    + r'("\s*$)'
)
if len(lock_pattern.findall(lock)) != 1:
    raise SystemExit(f'error: Cargo.lock must contain exactly one caur package at version {old}')

updated_manifest = manifest_pattern.sub(
    lambda item: item.group(1) + new + item.group(5), manifest, count=1
)
updated_lock = lock_pattern.sub(lambda item: item.group(1) + new + item.group(2), lock, count=1)

# Validate both inputs before replacing either file.
cargo_toml.write_text(updated_manifest)
cargo_lock.write_text(updated_lock)
print(f"{old} {new}")
PY
)

old=${result%% *}
new=${result#* }
echo "Bumped caur version: $old -> $new"
echo "Cargo.toml is the authoritative version; Cargo.lock was synchronized."
echo "Remember to ask the agent to update website/src/content/docs/docs/development/template-history.md."

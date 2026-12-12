#!/bin/bash
# make_release.sh - pack the Steam Frame app for a GitHub release. No sudo, changes nothing on the
# system; writes only into ./dist/ next to this script.
#
#   bash make_release.sh
#
# Output: dist/lipcam-frame.tar.gz  (a folder lipcam-frame/ with exactly the files below)
#         dist/SHA256SUMS           (checksum, to paste into the release notes)
# Upload lipcam-frame.tar.gz to the release under exactly this name, so the README's
# ".../releases/latest/download/lipcam-frame.tar.gz" link keeps working for every version.
# Only these files are published - never anything else from the project folder (the firmware
# dumps in analysis/ are the device maker's copyrighted firmware and must stay private).
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FILES=(install.sh uninstall.sh lipcam_stream.py README.md LICENSE)

cd "$HERE"
for f in "${FILES[@]}"; do [ -f "$f" ] || { echo "missing: $f"; exit 1; }; done
if grep -q "<your name or GitHub username>" LICENSE; then
    echo "Put your name or GitHub username into LICENSE first."; exit 1
fi
bash -n install.sh && bash -n uninstall.sh
python3 -B -c "import ast,sys; ast.parse(open('lipcam_stream.py').read())"
VERSION=$(python3 -B -c "import re; print(re.search(r'^VERSION = \"([^\"]+)\"', open('lipcam_stream.py').read(), re.M).group(1))")

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir "$STAGE/lipcam-frame"
for f in "${FILES[@]}"; do install -m 644 "$f" "$STAGE/lipcam-frame/$f"; done

mkdir -p dist
tar -C "$STAGE" --owner=0 --group=0 --numeric-owner --sort=name -czf dist/lipcam-frame.tar.gz lipcam-frame
(cd dist && sha256sum lipcam-frame.tar.gz > SHA256SUMS)
echo "lipcam_stream $VERSION"
tar -tzvf dist/lipcam-frame.tar.gz
cat dist/SHA256SUMS
echo "Upload dist/lipcam-frame.tar.gz to a GitHub release (tag e.g. v$VERSION)."

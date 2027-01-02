#!/usr/bin/env bash
# Get another integration of the family for a test, and print its checkout directory.
#
#   ci/fetch-companion.sh home-keeper v0.40.0
#   ci/fetch-companion.sh home-keeper-library release   # the newest stable release
#   ci/fetch-companion.sh home-keeper-library main
#   ci/fetch-companion.sh home-keeper-library <the full id of a commit>
#
# Each commit gets its own directory in .companions/ (git ignores it), so a second call
# uses what is there. The script only reads from GitHub.
set -euo pipefail
NAME="$1"
REF="$2"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
URL="https://github.com/prestomation/ha-$NAME"

if [ "$REF" = "release" ]; then
  REF="$(git ls-remote --tags --refs "$URL" | sed 's|.*refs/tags/||' \
    | grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' | sort -V | tail -1)"
  [ -n "$REF" ] || { echo "[companion] $URL has no stable release" >&2; exit 1; }
fi
if [[ "$REF" =~ ^([0-9a-f]{40}|[0-9a-f]{64})$ ]]; then
  COMMIT="$REF"
else
  COMMIT="$(git ls-remote "$URL" "$REF^{}" "$REF" | head -1 | cut -f1)"
  [ -n "$COMMIT" ] || { echo "[companion] $URL has no ref $REF" >&2; exit 1; }
fi

DEST="$ROOT/.companions/$NAME-$COMMIT"
if [ ! -d "$DEST" ]; then
  # Clone beside it and rename, so 2 calls at the same time cannot see half a clone.
  mkdir -p "$ROOT/.companions"
  NEW="$(mktemp -d "$ROOT/.companions/new.XXXXXX")"
  FORMAT=sha1
  [ "${#COMMIT}" = 64 ] && FORMAT=sha256
  git init --quiet --object-format="$FORMAT" "$NEW"
  git -C "$NEW" remote add origin "$URL"
  git -C "$NEW" fetch --quiet --depth 1 origin "$COMMIT"
  git -C "$NEW" -c advice.detachedHead=false checkout --quiet FETCH_HEAD
  python3 -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$NEW" "$DEST" \
    || [ -d "$DEST" ]
fi
echo "[companion] $NAME $REF is commit $COMMIT" >&2
echo "$DEST"

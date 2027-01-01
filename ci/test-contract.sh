#!/usr/bin/env bash
# The contract with Home Keeper Library: the pure core of this integration against the
# real pure code of the library. It needs requirements-test.txt and no Home Assistant.
#
#   bash ci/test-contract.sh main       # the newest commit of the library
#   bash ci/test-contract.sh release    # its newest stable release
#   LIBRARY_SRC=/path/to/checkout bash ci/test-contract.sh
#
# The tests skip with no LIBRARY_SRC. Here a skip is an error.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [ -z "${LIBRARY_SRC:-}" ]; then
  LIBRARY_SRC="$(bash ci/fetch-companion.sh home-keeper-library "${1:?main or release}")"
fi
export LIBRARY_SRC
OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT
python -m pytest tests/contract --confcutdir=tests/contract \
  -p no:pytest_homeassistant -v -rs | tee "$OUT"
if grep -qE "[0-9]+ skipped" "$OUT" || ! grep -qE "[0-9]+ passed" "$OUT"; then
  echo "[contract] a contract test skipped, or no test ran" >&2
  exit 1
fi

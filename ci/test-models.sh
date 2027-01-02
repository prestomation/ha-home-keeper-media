#!/usr/bin/env bash
# The model tests and the property tests of the core and of the scans with random inputs,
# and 20 times as many as on a pull request. A failure prints the sequence, and the seed
# makes the run again:
#
#   SEED=123 bash ci/test-models.sh
#
# Arguments go to pytest.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
SEED="${SEED:-$(python -c 'import secrets; print(secrets.randbelow(2**32))')}"
echo "[models] SEED=$SEED"
export HKM_HYPOTHESIS_PROFILE=nightly
if ! python -m pytest tests/unit/core tests/unit/test_scan_rows.py -p no:pytest_homeassistant \
  --hypothesis-seed="$SEED" --hypothesis-show-statistics "$@"; then
  echo "[models] The sequence is above. Run it again: SEED=$SEED bash ci/test-models.sh"
  exit 1
fi

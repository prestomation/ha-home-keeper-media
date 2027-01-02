#!/usr/bin/env bash
# The noise-budget tier (tests/noise). It starts its own Home Assistant on a copy of the
# fixture with the noise probe added, runs the scenarios, and stops it.
#
#   bash ci/test-noise.sh                       # check tests/noise/baseline.json
#   HKM_NOISE_UPDATE=1 bash ci/test-noise.sh    # write the measured numbers as budgets
#   KEEP_UP=1 bash ci/test-noise.sh             # leave the container running after
#
# Arguments go to pytest. The scenarios share state and run in file order.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
HA_CONFIG="$(mktemp -d "${TMPDIR:-/tmp}/hkm-noise-config.XXXXXX")"
export HA_CONFIG HA_PROJECT="${HA_PROJECT:-hkm-noise}" HA_PORT="${HA_PORT:-8123}"
cp -a tests/integration/ha_config/. "$HA_CONFIG/"
mkdir -p "$HA_CONFIG/custom_components"
cp -a tests/noise/hkm_noise_probe "$HA_CONFIG/custom_components/"
printf '\nhkm_noise_probe:\n' >> "$HA_CONFIG/configuration.yaml"

stop() {
  if [ "${KEEP_UP:-0}" != 1 ]; then bash ci/ha.sh down; fi
}
trap stop EXIT
bash ci/ha.sh up
python -m pytest tests/noise --confcutdir=tests/noise -v -rxX --tb=short \
  -p no:socket -p no:pytest_socket -p no:pytest_homeassistant "$@"

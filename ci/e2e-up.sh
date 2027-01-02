#!/usr/bin/env bash
# Start the Home Assistant of the browser tests: Home Keeper, Home Keeper Library and
# this integration on a new copy of the fixture. tests/e2e/global-setup.ts adds the data.
#
#   bash ci/e2e-up.sh         # start it. Run it again for a new copy.
#   bash ci/test-e2e.sh       # the tests
#   bash ci/e2e-down.sh       # stop it
#
# It uses port 8143 and the compose project hkm-e2e, so it can run beside another tier.
#
# Variables:
#   HOME_KEEPER_SRC, LIBRARY_SRC   a checkout with a built frontend. Default: the version
#                                  in ci/companions.env, which the script builds.
#   HA_TAG, HA_PORT                as in ci/ha.sh
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
# shellcheck source=ci/companions.env
. ci/companions.env

# A checkout with its built frontend. Arguments: name, ref, the domain.
companion() {
  local src frontend
  src="$(bash ci/fetch-companion.sh "$1" "$2")"
  frontend="$src/custom_components/$3/frontend"
  if [ ! -d "$frontend/dist" ]; then
    npm ci --ignore-scripts --no-audit --no-fund --prefix "$frontend" >&2
    npm run --silent build --prefix "$frontend" >&2
  fi
  echo "$src"
}
HOME_KEEPER_SRC="${HOME_KEEPER_SRC:-$(companion home-keeper "$HOME_KEEPER_REF" home_keeper)}"
LIBRARY_SRC="${LIBRARY_SRC:-$(companion home-keeper-library "$LIBRARY_REF" home_keeper_library)}"

HA_CONFIG="$(mktemp -d "${TMPDIR:-/tmp}/hkm-e2e-config.XXXXXX")"
cp -a tests/integration/ha_config/. tests/e2e/ha_config/. "$HA_CONFIG/"
cat tests/e2e/ha_config/dashboard.yaml >> "$HA_CONFIG/configuration.yaml"
python3 - "$HA_CONFIG/.storage/core.config_entries" tests/e2e/ha_config/entries.json <<'PY'
import json
import sys

path, extra = sys.argv[1:]
with open(path, encoding="utf-8") as file:
    document = json.load(file)
with open(extra, encoding="utf-8") as file:
    document["data"]["entries"] += json.load(file)
with open(path, "w", encoding="utf-8") as file:
    json.dump(document, file)
PY

export HOME_KEEPER_SRC LIBRARY_SRC HA_CONFIG
export HA_PORT="${HA_PORT:-8143}" HA_PROJECT="${HA_PROJECT:-hkm-e2e}"
export HA_COMPOSE="$ROOT/tests/e2e/docker-compose.yml"
bash ci/ha.sh down
exec bash ci/ha.sh up

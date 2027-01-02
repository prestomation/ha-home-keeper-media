#!/usr/bin/env bash
# The Home Assistant container of the Docker tiers.
#
#   ci/ha.sh up      start it on HA_CONFIG, and wait until it answers
#   ci/ha.sh logs    print its log
#   ci/ha.sh down    stop it. The config directory stays.
#
# Variables:
#   HA_TAG            image tag of Home Assistant (default: stable)
#   HA_PORT           port on this machine (default: 8123)
#   HA_CONFIG         config directory. Default: a new copy of the committed fixture, so
#                     no run changes tests/integration/ha_config.
#   HA_PROJECT        compose project name, for 2 containers side by side
#   HA_COMPOSE        one more compose file, such as the one of the browser tests
#   HOME_KEEPER_SRC   a checkout of Home Keeper. Default: the release in
#                     ci/companions.env.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export HA_TAG="${HA_TAG:-stable}" HA_PORT="${HA_PORT:-8123}"
COMPOSE=(docker compose --project-name "${HA_PROJECT:-hkm-integration}"
  -f "$ROOT/tests/integration/docker-compose.yml")
if [ -n "${HA_COMPOSE:-}" ]; then COMPOSE+=(-f "$HA_COMPOSE"); fi

case "${1:-}" in
  up)
    if [ -z "${HA_CONFIG:-}" ]; then
      HA_CONFIG="$(mktemp -d "${TMPDIR:-/tmp}/hkm-config.XXXXXX")"
      cp -a "$ROOT/tests/integration/ha_config/." "$HA_CONFIG/"
    fi
    if [ -z "${HOME_KEEPER_SRC:-}" ]; then
      # shellcheck source=ci/companions.env
      . "$ROOT/ci/companions.env"
      HOME_KEEPER_SRC="$(bash "$ROOT/ci/fetch-companion.sh" home-keeper "$HOME_KEEPER_REF")"
    fi
    export HA_CONFIG HOME_KEEPER_SRC
    bash "$ROOT/ci/build-frontend.sh" --if-old
    "${COMPOSE[@]}" up -d
    echo "[ha] Home Assistant $HA_TAG starts on port $HA_PORT with $HA_CONFIG"
    for _ in $(seq 1 90); do
      code="$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$HA_PORT/api/" || true)"
      if [ "$code" = 200 ] || [ "$code" = 401 ]; then
        "${COMPOSE[@]}" exec -T homeassistant python -c \
          'from homeassistant.const import __version__; print("[ha] version", __version__)' \
          || true
        exit 0
      fi
      sleep 2
    done
    echo "[ha] Home Assistant did not answer in 180 s" >&2
    "${COMPOSE[@]}" logs --no-color homeassistant >&2
    exit 1
    ;;
  logs) "${COMPOSE[@]}" logs --no-color homeassistant ;;
  down) "${COMPOSE[@]}" down ;;
  *) echo "usage: ci/ha.sh up|logs|down" >&2; exit 2 ;;
esac

#!/usr/bin/env bash
# Stop the Home Assistant of ci/e2e-up.sh. With "logs", print its log and leave it up.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export HA_PROJECT="${HA_PROJECT:-hkm-e2e}" HA_COMPOSE="$ROOT/tests/e2e/docker-compose.yml"
exec bash "$ROOT/ci/ha.sh" "${1:-down}"

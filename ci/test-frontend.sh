#!/usr/bin/env bash
# The tests of the frontend and of the docs site scripts: types, then vitest in jsdom.
# Arguments go to vitest. It needs no Home Assistant and no built bundle.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
FRONTEND=custom_components/home_keeper_media/frontend
[ -d node_modules ] || npm ci --ignore-scripts --no-audit --no-fund
[ -d "$FRONTEND/node_modules" ] \
  || npm ci --ignore-scripts --no-audit --no-fund --prefix "$FRONTEND"
npm run --silent --prefix "$FRONTEND" typecheck
npx vitest run "$@"

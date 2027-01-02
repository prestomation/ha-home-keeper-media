#!/usr/bin/env bash
# The browser tests (tests/e2e), against the Home Assistant of ci/e2e-up.sh. Arguments go
# to Playwright. CHROMIUM_EXEC names a Chromium that is here already.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../tests/e2e"
[ -d node_modules ] || npm ci --ignore-scripts --no-audit --no-fund
exec npx playwright test "$@"

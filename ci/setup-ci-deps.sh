#!/usr/bin/env bash
# Install what the CI jobs need, so the same commands run on this machine.
#
#   bash ci/setup-ci-deps.sh
#   source .venv/bin/activate
#
# The Python packages go in .venv, which git ignores. Vale goes in BIN_DIR (default:
# ~/.local/bin). The npm packages go in node_modules. A second run updates what is there.
# The Docker tiers also need Docker.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PYTHON="${PYTHON:-python3.14}"
BIN_DIR="${BIN_DIR:-$HOME/.local/bin}"

# The pins stay in the workflows, so this script cannot go stale.
read_vale_pin() {
  awk '
    /uses:[[:space:]]*vale-cli\/vale-action@/ { in_vale = 1; next }
    in_vale && /^[[:space:]]*-[[:space:]]/ { exit }
    in_vale && /^[[:space:]]*version:/ { gsub(/[^0-9.]/, ""); print; exit }
  ' .github/workflows/lint.yml
}
VALE_VERSION="${VALE_VERSION:-$(read_vale_pin)}"
MUTMUT="$(grep -oE 'mutmut==[0-9.]+' .github/workflows/mutation.yml | head -1)"

[ -x .venv/bin/python ] || "$PYTHON" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r requirements-test.txt \
  -r requirements-ha-test.txt -r requirements-typing.txt "$MUTMUT"
PYTHON=.venv/bin/python bash ci/install-ai-deps.sh

if [ "$("$BIN_DIR/vale" --version 2>/dev/null)" != "vale version $VALE_VERSION" ]; then
  case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) BUILD=Linux_64-bit ;;
    Linux-aarch64) BUILD=Linux_arm64 ;;
    Darwin-arm64) BUILD=macOS_arm64 ;;
    *) BUILD=macOS_64-bit ;;
  esac
  mkdir -p "$BIN_DIR"
  curl -fsSL "https://github.com/vale-cli/vale/releases/download/v$VALE_VERSION/vale_${VALE_VERSION}_$BUILD.tar.gz" \
    | tar -xz -C "$BIN_DIR" vale
fi
"$BIN_DIR/vale" sync

# The frontend: vitest and Stryker in the root, Rollup and TypeScript in the frontend,
# Playwright with its browser in tests/e2e, and Docusaurus in website.
for DIR in . custom_components/home_keeper_media/frontend tests/e2e website; do
  npm ci --ignore-scripts --no-audit --no-fund --prefix "$DIR"
done
(cd tests/e2e && npx playwright install --with-deps chromium) \
  || echo "[setup] No browser. Set CHROMIUM_EXEC to one that is here." >&2
echo "[setup] Done. Run: source .venv/bin/activate"

#!/usr/bin/env bash
# The component tier beside the real Home Keeper Library.
#
#   bash ci/test-with-library.sh main       # the newest commit of its main branch
#   bash ci/test-with-library.sh release    # its newest stable release
#   LIBRARY_SRC=/path/to/checkout bash ci/test-with-library.sh
#
# It runs every component test, and tests/component/with_library/ too.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [ -z "${LIBRARY_SRC:-}" ]; then
  LIBRARY_SRC="$(bash ci/fetch-companion.sh home-keeper-library "${1:?main or release}")"
fi
export LIBRARY_SRC
bash ci/test-python-component.sh -v

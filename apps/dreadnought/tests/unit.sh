#!/usr/bin/env bash
# Unit tests: the game rules (Node's built-in test runner) and the web server (Python unittest). No packages needed.
set -euo pipefail
cd "$(dirname "$0")/.."
command -v node >/dev/null || { echo "FAIL: node is not installed" >&2; exit 1; }
node --test tests/rules.test.js
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v

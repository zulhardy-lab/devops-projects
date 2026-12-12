#!/usr/bin/env bash
# Unit tests (pytest) in a throwaway virtual environment, so nothing is installed on the machine.
# Set TEST_DATABASE_URL (postgresql+psycopg://...) to run the same tests against PostgreSQL instead of SQLite.
set -euo pipefail
cd "$(dirname "$0")/.."
venv="$(mktemp -d)"
trap 'rm -rf "${venv}"' EXIT
python3 -m venv "${venv}"
bindir="${venv}/bin"
[ -d "${bindir}" ] || bindir="${venv}/Scripts"
"${bindir}/python" -m pip install -q -r app/requirements.txt pytest pyyaml
PYTHONDONTWRITEBYTECODE=1 "${bindir}/python" -m pytest -p no:cacheprovider tests -q "$@"

#!/usr/bin/env bash
# Lint checks for every PR (yamllint, shellcheck). Pipeline YAML only calls this script, so the same
# check can move to Azure Pipelines later without rewriting the logic.
set -euo pipefail

cd "$(dirname "$0")/.."

echo "== yamllint =="
# Chart templates hold Helm's {{ }} and are not YAML until rendered: scripts/chart-check.sh checks the rendered output.
yamllint -d "{extends: relaxed, ignore: ['apps/*/chart/templates/']}" .

echo "== shellcheck =="
command -v shellcheck >/dev/null || { echo "shellcheck not installed" >&2; exit 1; }
shellcheck scripts/*.sh scripts/lib/*.sh scripts/tests/*.sh
shopt -s nullglob
app_scripts=(apps/*/tests/*.sh)
[ "${#app_scripts[@]}" -eq 0 ] || shellcheck "${app_scripts[@]}"

echo "== script tests =="
for t in scripts/tests/*-test.sh; do bash "${t}"; done

echo "All checks passed."

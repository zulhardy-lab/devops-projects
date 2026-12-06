#!/usr/bin/env bash
# Tests for scripts/changed-apps.sh: what counts as an app (a folder with k8s/ or chart/, never both),
# in scratch git repos (no cluster, no network).
#   bash scripts/tests/changed-apps-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}

git_in() { git -C "$1" -c user.email=t@example.com -c user.name=test "${@:2}"; }

# new_repo DIR -> scratch repo that holds a copy of the script under test
new_repo() {
  mkdir -p "$1/scripts" "$1/apps"
  cp "${repo}/scripts/changed-apps.sh" "$1/scripts/"
  git init -q "$1"
}
# add_file DIR PATH -> creates the file (and its folders) with one line of content
add_file() { mkdir -p "$(dirname "$1/$2")"; echo "x" > "$1/$2"; }
# run_in DIR ARGS... -> runs the script there; stdout in ${work}/out, stderr in ${work}/err, status in ${work}/status
run_in() {
  local dir="$1"; shift
  set +e
  ( cd "${dir}" && bash scripts/changed-apps.sh "$@" ) > "${work}/out" 2> "${work}/err"
  echo "$?" > "${work}/status"
  set -e
}
prints() {  # prints EXPECTED -> the last run succeeded and printed exactly EXPECTED
  [ "$(cat "${work}/status")" = "0" ] && [ "$(cat "${work}/out")" = "$1" ]
}
fails_saying() {  # fails_saying TEXT -> the last run failed and said TEXT on stderr
  [ "$(cat "${work}/status")" != "0" ] && grep -qF -- "$1" "${work}/err"
}

# --- Repo A: apps with k8s/, with chart/, the template, and one that is deleted later
a="${work}/a"
new_repo "${a}"
add_file "${a}" apps/old/k8s/10-deployment.yaml
add_file "${a}" apps/new/chart/Chart.yaml
add_file "${a}" apps/new/chart/values.yaml
add_file "${a}" apps/template/k8s/10-deployment.yaml
add_file "${a}" apps/gone/k8s/10-deployment.yaml
git_in "${a}" add -A && git_in "${a}" commit -q -m one
c1="$(git_in "${a}" rev-parse HEAD)"
echo "changed" > "${a}/apps/new/chart/values.yaml"
git_in "${a}" commit -q -am two
c2="$(git_in "${a}" rev-parse HEAD)"
git_in "${a}" rm -rq apps/gone && git_in "${a}" commit -q -m three
c3="$(git_in "${a}" rev-parse HEAD)"

run_in "${a}" dispatch all
check "dispatch all lists k8s apps and chart apps" prints '["new", "old", "template"]'
run_in "${a}" dispatch new
check "dispatch NAME accepts an app that has only chart/" prints '["new"]'
run_in "${a}" dispatch nope
check "dispatch of an unknown app fails" fails_saying "not found"
run_in "${a}" push "${c1}" "${c2}"
check "push lists a chart app whose chart changed" prints '["new"]'
run_in "${a}" push "${c2}" "${c3}"
check "push ignores a deleted app" prints '[]'
run_in "${a}" push "${c1}" "${c3}"
check "push after a change and a deletion lists only the changed app" prints '["new"]'

touch "${a}/apps/new/deploy.disabled"
run_in "${a}" deployable '["new","old"]'
check "deployable drops a chart app with deploy.disabled" prints '["old"]'
run_in "${a}" releasable '["new","template"]'
check "releasable drops the template and keeps the chart app" prints '["new"]'

# --- Repo B: an app with both k8s/ and chart/ must fail loudly, never deploy one silently
b="${work}/b"
new_repo "${b}"
add_file "${b}" apps/both/k8s/10-deployment.yaml
add_file "${b}" apps/both/chart/Chart.yaml
git_in "${b}" add -A && git_in "${b}" commit -q -m one
b1="$(git_in "${b}" rev-parse HEAD)"
echo "changed" > "${b}/apps/both/chart/Chart.yaml"
git_in "${b}" commit -q -am two
b2="$(git_in "${b}" rev-parse HEAD)"

run_in "${b}" dispatch all
check "dispatch all rejects an app with both k8s/ and chart/" fails_saying "apps/both has both k8s/ and chart/ (use one)"
run_in "${b}" dispatch both
check "dispatch NAME rejects an app with both" fails_saying "apps/both has both k8s/ and chart/ (use one)"
run_in "${b}" push "${b1}" "${b2}"
check "push rejects an app with both" fails_saying "apps/both has both k8s/ and chart/ (use one)"

# --- Repo C: which method deploys an app (apps/NAME/argocd.yaml present = ArgoCD, otherwise push)
c="${work}/c"
new_repo "${c}"
add_file "${c}" apps/pushy/k8s/10-deployment.yaml
add_file "${c}" apps/pushy-chart/chart/Chart.yaml
add_file "${c}" apps/argo/chart/Chart.yaml
printf 'app: argo
' > "${c}/apps/argo/argocd.yaml"
run_in "${c}" deployable-by push '["argo","pushy","pushy-chart"]'
check "deployable-by push keeps apps without argocd.yaml" prints '["pushy", "pushy-chart"]'
run_in "${c}" deployable-by argocd '["argo","pushy","pushy-chart"]'
check "deployable-by argocd keeps apps with argocd.yaml" prints '["argo"]'
run_in "${c}" deployable-by push '[]'
check "deployable-by push of an empty list is empty" prints '[]'
run_in "${c}" deployable-by sideways '["argo"]'
check "deployable-by rejects an unknown method" fails_saying "unknown method"
add_file "${c}" apps/argo-k8s/k8s/10-deployment.yaml
printf 'app: argo-k8s
' > "${c}/apps/argo-k8s/argocd.yaml"
run_in "${c}" deployable-by push '["argo-k8s"]'
check "an app with argocd.yaml but no chart/ is an error" fails_saying "apps/argo-k8s has argocd.yaml but no chart/"
run_in "${c}" deployable-by argocd '["argo-k8s"]'
check "...also when asked for the ArgoCD apps" fails_saying "apps/argo-k8s has argocd.yaml but no chart/"

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All changed-apps checks passed."

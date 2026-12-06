#!/usr/bin/env bash
# changed-apps.sh push BEFORE AFTER   -> JSON list of apps to build/deploy for a push
# changed-apps.sh dispatch APP|all    -> JSON list for a manual run
# changed-apps.sh deployable JSON     -> the same list without apps that have deploying switched off
# changed-apps.sh deployable-by push|argocd JSON -> the same list, only the apps that method deploys
#                                       (argocd: the app has apps/NAME/argocd.yaml; push: it has not)
# changed-apps.sh releasable JSON     -> the same list without apps/template, which is never published or deployed
#                                       (it's the folder new apps are copied from; PR checks still test it)
#
# Switching deploys off for an app: add the file apps/NAME/deploy.disabled (its text says why). The app is
# still tested, scanned and built, but not onboarded and not deployed to DEV or PRD. Delete the file to switch
# deploying back on.
# An app is deployed by exactly one method. The default is push: the apps workflow runs kubectl apply (deploy.sh).
# An app with apps/NAME/argocd.yaml is deployed by ArgoCD instead (it needs a chart/); the workflow still tests,
# scans, builds and onboards it, but never deploys it.
# An "app" is any folder apps/NAME that has a k8s/ folder (plain manifests) or a chart/ folder (Helm chart).
# Having both is an error: it would be unclear which one gets deployed.
# If shared pipeline files changed (scripts/, .github/, .trivyignore), every app is rebuilt/redeployed. Other files
# outside apps/ (README.md, AGENTS.md, docs/, .gitignore) don't affect any app, so they don't pull other apps in.
# Deleted apps are ignored: removing a running app is a manual, irreversible step.
set -euo pipefail
cd "$(dirname "$0")/.."

# app_kind NAME -> "k8s" or "chart"; prints nothing if apps/NAME is not an app; fails if it has both.
app_kind() {
  local has_k8s="" has_chart=""
  if [ -d "apps/$1/k8s" ]; then has_k8s=1; fi
  if [ -d "apps/$1/chart" ]; then has_chart=1; fi
  if [ -n "${has_k8s}" ] && [ -n "${has_chart}" ]; then
    echo "apps/$1 has both k8s/ and chart/ (use one)" >&2
    return 1
  fi
  if [ -n "${has_k8s}" ]; then echo k8s; fi
  if [ -n "${has_chart}" ]; then echo chart; fi
}
all_apps() {
  local d a kind
  for d in apps/*/; do
    a="$(basename "${d}")"
    kind="$(app_kind "${a}")" || return 1
    if [ -n "${kind}" ]; then echo "${a}"; fi
  done
}
to_json() { python3 -I -c 'import json,sys; print(json.dumps(sorted(set(l.strip() for l in sys.stdin if l.strip()))))'; }

mode="${1:?usage: changed-apps.sh push BEFORE AFTER | dispatch APP|all}"
case "${mode}" in
  dispatch)
    want="${2:-all}"
    if [ "${want}" = "all" ]; then all_apps | to_json; else
      kind="$(app_kind "${want}")"
      [ -n "${kind}" ] || { echo "apps/${want} not found (an app has a k8s/ or a chart/ folder)" >&2; exit 1; }
      echo "${want}" | to_json
    fi
    ;;
  push)
    before="${2:-}"; after="${3:?missing AFTER}"
    if [ -z "${before}" ] || [ "${before}" = "0000000000000000000000000000000000000000" ] || \
       ! git cat-file -e "${before}^{commit}" 2>/dev/null; then
      all_apps | to_json; exit 0
    fi
    changed="$(git diff --name-only "${before}" "${after}")"
    if echo "${changed}" | grep -qE '^(scripts/|\.github/|\.trivyignore$)'; then
      all_apps | to_json
    else
      echo "${changed}" | awk -F/ '$1 == "apps" {print $2}' | while read -r a; do
        # "if", not "&&": a deleted app listed last must not make the loop (and so this script) fail.
        kind="$(app_kind "${a}")" || exit 1
        if [ -n "${kind}" ]; then echo "${a}"; fi
      done | to_json
    fi
    ;;
  deployable)
    echo "${2:?missing JSON list}" | python3 -I -c 'import json,sys; [print(a) for a in json.load(sys.stdin)]' |
      while read -r a; do [ -f "apps/${a}/deploy.disabled" ] || echo "${a}"; done | to_json
    ;;
  deployable-by)
    method="${2:?missing method (push or argocd)}"
    case "${method}" in push|argocd) ;; *) echo "unknown method ${method} (push or argocd)" >&2; exit 1 ;; esac
    echo "${3:?missing JSON list}" | python3 -I -c 'import json,sys; [print(a) for a in json.load(sys.stdin)]' |
      while read -r a; do
        if [ -f "apps/${a}/argocd.yaml" ] && [ ! -d "apps/${a}/chart" ]; then
          echo "apps/${a} has argocd.yaml but no chart/ (an ArgoCD app is deployed from a chart)" >&2; exit 1
        fi
        if [ -f "apps/${a}/argocd.yaml" ]; then by=argocd; else by=push; fi
        if [ "${by}" = "${method}" ]; then echo "${a}"; fi
      done | to_json
    ;;
  releasable)
    echo "${2:?missing JSON list}" |
      python3 -I -c 'import json,sys; [print(a) for a in json.load(sys.stdin) if a != "template"]' | to_json
    ;;
  *) echo "unknown mode ${mode}" >&2; exit 1 ;;
esac

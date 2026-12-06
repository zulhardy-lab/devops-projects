#!/usr/bin/env bash
# App pipeline steps that run on the homelab's self-hosted runner (master01), from .github/workflows/apps.yml.
# GitHub Actions only. This repo onboards its own apps: for each app it runs the private-homelab repo's
# scripts/onboard-app.sh (checked out to .homelab/ by apps.yml) as the Kubernetes account app-onboarder, which the
# homelab limits (RBAC + ValidatingAdmissionPolicy homelab-app-onboarder) to the app's namespaces <app>-uat /
# <app>-prd, their deployer / app-reader accounts and fixed RoleBindings. The homelab decides what an app gets.
#
#   ci-apps.sh onboarded '["app1","app2"]' OUTFILE -> onboards each app (UAT and PRD) and writes the JSON list of
#                                                   those that were onboarded to OUTFILE; prints a warning for
#                                                   each one that wasn't (OpenBao role projects-onboard:
#                                                   10-minute app-onboarder token)
#   ci-apps.sh deploy APP uat|prd                  -> deploy with that environment's 10-minute deployer token
#                                                   (OpenBao role uat-deployer / prd-deployer), then smoke-test
#                                                   through the Ingress
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib/ci-openbao-login.sh
source scripts/lib/ci-openbao-login.sh
# shellcheck source=scripts/lib/envs.sh
source scripts/lib/envs.sh

[ -r /etc/rancher/k3s/server-ca.crt ] || { echo "Missing /etc/rancher/k3s/server-ca.crt (not on the homelab runner?)" >&2; exit 1; }

work="$(mktemp -d "${RUNNER_TEMP:-/tmp}/apps.XXXXXX")"
chmod 700 "${work}"
cleanup() { openbao_logout; rm -rf "${work}"; }
trap cleanup EXIT

case "${1:-}" in
  onboarded)
    apps_json="${2:?missing apps JSON}"; out="${3:?missing OUTFILE}"
    onboard=.homelab/scripts/onboard-app.sh
    [ -f "${onboard}" ] || { echo "Missing ${onboard} (the homelab checkout in apps.yml)" >&2; exit 1; }
    echo "== OpenBao login (projects-onboard)"; openbao_login projects-onboard
    openbao_k8s_token app-onboarder openbao "${work}/onboarder.jwt"
    write_kubeconfig "${work}/onboarder.kubeconfig" "${work}/onboarder.jwt" default
    export KUBECONFIG="${work}/onboarder.kubeconfig"
    # Fail closed: app-onboarder must NOT be able to create a namespace outside the app pattern. If it can, the
    # homelab's admission policy isn't enforcing, so don't use this account at all.
    if kubectl create namespace kube-guard-uat --dry-run=server -o name >/dev/null 2>&1; then
      echo "Admission guard homelab-app-onboarder is not enforcing. Refusing to onboard." >&2
      exit 1
    fi
    ready=()
    while read -r app; do
      [ -n "${app}" ] || continue
      if bash "${onboard}" "${app}" </dev/null; then
        ready+=("${app}")
      else
        echo "::warning title=${app} not onboarded::${app} could not be onboarded (see the log above), so it is not deployed."
      fi
    done < <(python3 -I -c 'import json,sys; print("\n".join(json.loads(sys.argv[1])))' "${apps_json}")
    python3 -I -c 'import json,sys; print(json.dumps(sys.argv[1:]))' "${ready[@]}" > "${out}"
    echo "Onboarded (will deploy): $(cat "${out}")"
    ;;

  deploy)
    app="${2:?missing APP}"; env="${3:?missing ENV}"
    env_check "${env}"
    if [ -f "apps/${app}/deploy.disabled" ]; then
      echo "Deploying ${app} is switched off (apps/${app}/deploy.disabled). Not deploying." >&2; exit 1
    fi
    if [ -f "apps/${app}/argocd.yaml" ]; then
      echo "apps/${app} is deployed by ArgoCD (apps/${app}/argocd.yaml). Not deploying it from here." >&2; exit 1
    fi
    if [ "${env}" = "prd" ]; then echo "== Approval gate"; require_protected_environment prd; fi
    echo "== OpenBao login (projects-${env})"; openbao_login "projects-${env}"
    openbao_k8s_token "${env}-deployer" "${app}-${env}" "${work}/deployer.jwt"
    write_kubeconfig "${work}/deployer.kubeconfig" "${work}/deployer.jwt" "${app}-${env}"
    KUBECONFIG="${work}/deployer.kubeconfig" scripts/deploy.sh "${app}" "${env}"

    echo "== Smoke test (${env})"
    host="$(env_host "${app}" "${env}")"; ip="$(env_node_ip "${env}")"
    if ! app_has_ingress "${app}"; then
      echo "${app} has no Ingress: nothing reachable from outside to smoke-test."
    elif [ -x "apps/${app}/tests/integration.sh" ]; then
      # Wait for the app itself, not just for Traefik. On an app's first deploy Traefik answers with its own pages
      # for a moment: 404 until it has loaded the new Ingress, then 5xx (e.g. 503) until it has the new pod.
      # So keep waiting on 000 (no connection), 404 and 5xx; any other answer comes from the app.
      ok=""; code=""
      for _ in $(seq 1 20); do
        code="$(curl -s -o /dev/null -w '%{http_code}' -H "Host: ${host}" "http://${ip}/" || true)"
        case "${code}" in 000|404|5??|"") ;; *) ok=1; break ;; esac
        sleep 3
      done
      [ -n "${ok}" ] || { echo "Ingress ${host} not answering (last HTTP code: ${code:-none})." >&2; exit 1; }
      echo "Ingress ${host} answered HTTP ${code}."
      "apps/${app}/tests/integration.sh" "http://${ip}" "${host}"
    else
      echo "FAIL: ${app} has an Ingress but no apps/${app}/tests/integration.sh" >&2; exit 1
    fi
    ;;

  *) echo "usage: ci-apps.sh onboarded JSON OUTFILE | deploy APP uat|prd" >&2; exit 1 ;;
esac

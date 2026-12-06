#!/usr/bin/env bash
# Tests for scripts/deploy.sh with a Helm chart app (rendered with helm template) and with a plain-manifest app
# (unchanged behaviour), using a fake kubectl (no cluster) and the real, pinned Helm.
#   bash scripts/tests/deploy-chart-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}

# Fake kubectl: logs its arguments; for "apply" it also keeps what was piped in.
mkdir -p "${work}/bin"
cat > "${work}/bin/kubectl" <<'FAKE'
#!/usr/bin/env bash
echo "ARGS $*" >> "${FAKE_LOG}"
case "${1:-}" in apply) { echo "=== apply $*"; cat; } >> "${FAKE_STDIN}" ;; esac
FAKE
chmod +x "${work}/bin/kubectl"
export FAKE_LOG="${work}/kubectl.log" FAKE_STDIN="${work}/kubectl.stdin"

# Scratch repo: the real scripts, the real dreadnought chart, and a plain-manifest app "legacy"
mkdir -p "${work}/repo/apps/legacy/k8s" "${work}/repo/apps/noingress/k8s"
cp -r "${repo}/scripts" "${work}/repo/scripts"
cp -r "${repo}/apps/dreadnought" "${work}/repo/apps/dreadnought"
rm -rf "${work}/repo/apps/dreadnought/app"  # no Dockerfile: the image comes only from APP_IMAGE
rm -f "${work}/repo/apps/dreadnought/argocd.yaml"  # these cases deploy by push; the ArgoCD case adds it back
printf 'kind: Deployment\nmetadata:\n  name: APP_NAME\nspec:\n  template:\n    spec:\n      containers:\n        - image: APP_IMAGE\n' \
  > "${work}/repo/apps/legacy/k8s/10-deployment.yaml"
printf 'kind: Ingress\nspec:\n  rules:\n    - host: APP_INGRESS_HOST\n' > "${work}/repo/apps/legacy/k8s/30-ingress.yaml"
printf 'kind: Deployment\nmetadata:\n  name: APP_NAME\n' > "${work}/repo/apps/noingress/k8s/10-deployment.yaml"
cd "${work}/repo"
# shellcheck source=scripts/lib/install-helm.sh
source scripts/lib/install-helm.sh
install_helm > /dev/null
export PATH="${work}/bin:${PATH}"

image=ghcr.io/zulhardy-lab/dreadnought:sha-abc
# deploy APP ENV [VAR=value ...] -> runs deploy.sh with a clean log; output in ${work}/deploy.out, status returned
deploy() {
  local app="$1" env="$2"; shift 2
  : > "${FAKE_LOG}"; : > "${FAKE_STDIN}"
  env APP_IMAGE="${APP_IMAGE-${image}}" "$@" bash scripts/deploy.sh "${app}" "${env}" > "${work}/deploy.out" 2>&1
}
lacks() { ! grep -q -- "$1" "$2"; }  # lacks PATTERN FILE: PATTERN does not appear in FILE
count_applies() { grep -c '^ARGS apply' "${FAKE_LOG}" || true; }

# --- An app that ArgoCD deploys is never applied from here (UAT would undo it, PRD would turn OutOfSync)
printf 'app: dreadnought
' > apps/dreadnought/argocd.yaml
refuses() { ! deploy dreadnought uat; }
check "ArgoCD app: deploy.sh refuses" refuses
check "ArgoCD app: the refusal says why" grep -qF "is deployed by ArgoCD" "${work}/deploy.out"
check "ArgoCD app: nothing was applied" test "$(count_applies)" -eq 0
rm -f apps/dreadnought/argocd.yaml

# --- A chart app
check "chart app: deploy.sh succeeds" deploy dreadnought uat
check "chart app: one apply, into the app's namespace, from stdin" \
  grep -qxF "ARGS apply -n dreadnought-uat -f -" "${FAKE_LOG}"
check "chart app: applies once" test "$(count_applies)" -eq 1
check "chart app: the image is the one given" grep -qF "image: ${image}" "${FAKE_STDIN}"
check "chart app: UAT host" grep -qF "host: dreadnought.192.168.0.120.nip.io" "${FAKE_STDIN}"
check "chart app: no placeholder is left" lacks "APP_" "${FAKE_STDIN}"

check "chart app: PRD deploy succeeds" deploy dreadnought prd
check "chart app: PRD host" grep -qF "host: dreadnought.192.168.0.121.nip.io" "${FAKE_STDIN}"
check "chart app: PRD namespace" grep -qxF "ARGS apply -n dreadnought-prd -f -" "${FAKE_LOG}"

check "chart app: deploy with APP_INGRESS_HOST succeeds" deploy dreadnought uat APP_INGRESS_HOST=custom.example.com
check "chart app: APP_INGRESS_HOST overrides the host" grep -qF "host: custom.example.com" "${FAKE_STDIN}"

check "chart app: deploy with SKIP_INGRESS=1 succeeds" deploy dreadnought uat SKIP_INGRESS=1
check "chart app: SKIP_INGRESS=1 leaves the Ingress out" lacks "^kind: Ingress" "${FAKE_STDIN}"
check "chart app: SKIP_INGRESS=1 still applies the Deployment" grep -q "^kind: Deployment" "${FAKE_STDIN}"

# No image: must stop on the chart's own "image is required" before anything is applied
fails_for_missing_image() {
  : > "${FAKE_LOG}"; : > "${FAKE_STDIN}"
  if env APP_IMAGE= bash scripts/deploy.sh dreadnought uat > "${work}/noimage.out" 2>&1; then return 1; fi
  grep -qF "image is required" "${work}/noimage.out"
}
check "chart app: no image fails, saying why" fails_for_missing_image
check "chart app: no image applies nothing" test "$(count_applies)" -eq 0

# --- A plain-manifest app keeps its old behaviour (placeholders replaced by sed)
check "plain app: deploy succeeds" deploy legacy uat
check "plain app: one apply per numbered file" test "$(count_applies)" -eq 2
check "plain app: image placeholder replaced" grep -qF "image: ${image}" "${FAKE_STDIN}"
check "plain app: host placeholder replaced" grep -qF "host: legacy.192.168.0.120.nip.io" "${FAKE_STDIN}"
check "plain app: name placeholder replaced" grep -qF "name: legacy" "${FAKE_STDIN}"

# --- app_has_ingress, used by the smoke test in ci-apps.sh
# shellcheck source=scripts/lib/envs.sh
source scripts/lib/envs.sh
check "app_has_ingress: chart app with an Ingress template" app_has_ingress dreadnought
check "app_has_ingress: plain app with an Ingress manifest" app_has_ingress legacy
no_ingress() { declare -F app_has_ingress > /dev/null && ! app_has_ingress "$1"; }
check "app_has_ingress: app without an Ingress" no_ingress noingress
check "ci-apps.sh asks app_has_ingress instead of looking only in k8s/" \
  bash -c 'grep -q "app_has_ingress" scripts/ci-apps.sh && ! grep -q "k8s/\[0-9\]" scripts/ci-apps.sh'

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All deploy-chart checks passed."

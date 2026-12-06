#!/usr/bin/env bash
# Tests for scripts/chart-check.sh (and its wiring into unit-test.sh): one good chart and one broken chart per rule,
# in a scratch copy of scripts/. Needs Helm: it is installed the same way the pipeline does (install-helm.sh).
#   bash scripts/tests/chart-check-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}

mkdir -p "${work}/repo"
cp -r "${repo}/scripts" "${work}/repo/scripts"
cd "${work}/repo"

# write_chart NAME [REPLICAS] [SPREAD yes|no] -> apps/NAME with a small valid chart, an app/Dockerfile and a unit test
write_chart() {
  local name="$1" replicas="${2:-2}" spread="${3:-yes}" d="apps/$1"
  mkdir -p "${d}/chart/templates" "${d}/app" "${d}/tests"
  echo "FROM scratch" > "${d}/app/Dockerfile"
  printf '#!/usr/bin/env bash\nexit 0\n' > "${d}/tests/unit.sh"; chmod +x "${d}/tests/unit.sh"
  printf 'apiVersion: v2\nname: %s\nversion: 0.1.0\n' "${name}" > "${d}/chart/Chart.yaml"
  printf 'replicas: %s\ningress:\n  host: ""\n' "${replicas}" > "${d}/chart/values.yaml"
  printf 'ingress:\n  host: %s.192.168.0.120.nip.io\n' "${name}" > "${d}/chart/values-uat.yaml"
  printf 'ingress:\n  host: %s.192.168.0.121.nip.io\n' "${name}" > "${d}/chart/values-prd.yaml"
  {
    printf 'apiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: %s\nspec:\n' "${name}"
    printf '  replicas: {{ .Values.replicas }}\n  selector:\n    matchLabels:\n      app: %s\n' "${name}"
    printf '  template:\n    metadata:\n      labels:\n        app: %s\n    spec:\n' "${name}"
    if [ "${spread}" = "yes" ]; then
      printf '      topologySpreadConstraints:\n        - maxSkew: 1\n          topologyKey: kubernetes.io/hostname\n'
      printf '          whenUnsatisfiable: DoNotSchedule\n          labelSelector:\n            matchLabels:\n              app: %s\n' "${name}"
    fi
    printf '      containers:\n        - name: app\n'
    printf '          image: {{ required "image is required (full image reference)" .Values.image }}\n'
  } > "${d}/chart/templates/deployment.yaml"
  printf 'apiVersion: v1\nkind: Service\nmetadata:\n  name: %s\nspec:\n  selector:\n    app: %s\n  ports:\n    - port: 80\n' \
    "${name}" "${name}" > "${d}/chart/templates/service.yaml"
  {
    printf 'apiVersion: networking.k8s.io/v1\nkind: Ingress\nmetadata:\n  name: %s\nspec:\n  rules:\n' "${name}"
    printf '    - host: {{ .Values.ingress.host }}\n      http:\n        paths:\n          - path: /\n            pathType: Prefix\n'
    printf '            backend:\n              service:\n                name: %s\n                port:\n                  number: 80\n' "${name}"
  } > "${d}/chart/templates/ingress.yaml"
}

# fails_with APP TEXT -> chart-check.sh APP exits non-zero and says TEXT
fails_with() {
  local out status
  set +e; out="$(bash scripts/chart-check.sh "$1" 2>&1)"; status=$?; set -e
  if [ "${status}" -ne 0 ] && grep -qF -- "$2" <<<"${out}"; then return 0; fi
  echo "${out}" | tail -5 >&2
  return 1
}
passes() { bash scripts/chart-check.sh "$1" > "${work}/ok.out" 2>&1 || { tail -5 "${work}/ok.out" >&2; return 1; }; }

write_chart good
check "a good chart passes" passes good

write_chart bad-secret
printf 'apiVersion: v1\nkind: Secret\nmetadata:\n  name: bad-secret\n' > apps/bad-secret/chart/templates/secret.yaml
check "a Secret in a chart fails" fails_with bad-secret "renders a Secret"

write_chart bad-namespace
sed -i 's/^  name: bad-namespace$/  name: bad-namespace\n  namespace: default/' apps/bad-namespace/chart/templates/deployment.yaml
check "a namespace: line fails" fails_with bad-namespace "namespace: line"

write_chart bad-replicas 1
check "one replica fails" fails_with bad-replicas "fewer than 2 replicas"

write_chart bad-spread 2 no
check "no spread constraint fails" fails_with bad-spread "topologySpreadConstraints"

write_chart bad-host
printf 'ingress:\n  host: wrong.example.com\n' > apps/bad-host/chart/values-uat.yaml
check "an Ingress host that differs from envs.sh fails" fails_with bad-host "Ingress host"

write_chart bad-image-default
printf 'image: ghcr.io/zulhardy-lab/x:sha-1\n' >> apps/bad-image-default/chart/values.yaml
check "a default image fails (image must be required)" fails_with bad-image-default "renders without image"

write_chart bad-kind
printf 'apiVersion: apps/v1\nkind: DaemonSet\nmetadata:\n  name: bad-kind\n' > apps/bad-kind/chart/templates/ds.yaml
check "a kind that is not allowed fails" fails_with bad-kind "kind DaemonSet is not allowed"

write_chart bad-nodeselector
sed -i 's/^      containers:$/      nodeSelector:\n        disk: ssd\n      containers:/' apps/bad-nodeselector/chart/templates/deployment.yaml
check "a nodeSelector fails" fails_with bad-nodeselector "nodeSelector"

write_chart bad-both
mkdir -p apps/bad-both/k8s
check "k8s/ next to chart/ fails" fails_with bad-both "has both k8s/ and chart/"

write_chart bad-name
printf 'apiVersion: v2\nname: other\nversion: 0.1.0\n' > apps/bad-name/chart/Chart.yaml
check "a chart name that differs from the folder fails" fails_with bad-name "chart name"

# write_argocd NAME [prune yes|no] -> a good chart app that also opts in to ArgoCD (argocd.yaml). Every object of an
# ArgoCD app's chart carries argocd.argoproj.io/sync-options: Prune=false (ArgoCD never deletes it, even on a ticked Prune).
write_argocd() {
  local name="$1" prune="${2:-yes}" d="apps/$1" f
  write_chart "${name}"
  printf 'app: %s\n' "${name}" > "${d}/argocd.yaml"
  if [ "${prune}" = "yes" ]; then
    for f in "${d}"/chart/templates/*.yaml; do
      sed -i 's|^metadata:$|metadata:\n  annotations:\n    argocd.argoproj.io/sync-options: Prune=false|' "${f}"
    done
  fi
}

write_argocd good-argo
check "an ArgoCD app whose objects all carry Prune=false passes" passes good-argo

write_argocd argo-no-prune no
check "an ArgoCD app without Prune=false fails" fails_with argo-no-prune "Prune=false"

write_argocd argo-one-missing
sed -i '/argocd.argoproj.io\/sync-options/d; /^  annotations:$/d' apps/argo-one-missing/chart/templates/service.yaml
check "one object without Prune=false fails, and the message names its kind" fails_with argo-one-missing "Service"

write_argocd argo-pod-annotation no
sed -i 's|^    metadata:$|    metadata:\n      annotations:\n        argocd.argoproj.io/sync-options: Prune=false|' apps/argo-pod-annotation/chart/templates/deployment.yaml
check "Prune=false on the pod template does not count for the Deployment" fails_with argo-pod-annotation "Prune=false"

write_argocd argo-wrong-name
printf 'app: someone-else\n' > apps/argo-wrong-name/argocd.yaml
check "argocd.yaml naming another app fails" fails_with argo-wrong-name "must contain exactly"

write_argocd argo-extra-key
printf 'app: argo-extra-key\nextra: 1\n' > apps/argo-extra-key/argocd.yaml
check "argocd.yaml with another key fails" fails_with argo-extra-key "must contain exactly"

write_argocd argo-disabled
echo "stopped" > apps/argo-disabled/deploy.disabled
check "argocd.yaml next to deploy.disabled fails" fails_with argo-disabled "deploy.disabled"

mkdir -p apps/argo-k8s/k8s
printf 'app: argo-k8s\n' > apps/argo-k8s/argocd.yaml
check "argocd.yaml without a chart fails" fails_with argo-k8s "needs apps/argo-k8s/chart"
check "unit-test.sh fails for argocd.yaml without a chart" bash -c '! bash scripts/unit-test.sh argo-k8s'
check "unit-test.sh fails for an ArgoCD app without Prune=false" bash -c '! bash scripts/unit-test.sh argo-no-prune'
check "unit-test.sh passes for a good ArgoCD app" bash scripts/unit-test.sh good-argo

# Wiring: unit-test.sh runs the chart check before the app's own tests
check "unit-test.sh passes for a good chart app" bash scripts/unit-test.sh good
check "unit-test.sh fails for a chart app that breaks a rule" bash -c '! bash scripts/unit-test.sh bad-secret'

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All chart-check checks passed."

#!/usr/bin/env bash
# chart-check.sh APP -> checks the Helm chart apps/APP/chart against the repo's manifest rules (README, "Rules for
# your Kubernetes files"), in both environments. Prints one "FAIL: ..." line per problem; exits 1 if there are any.
# Run by unit-test.sh (so by the PR checks and by the apps workflow) for every app that has a chart/.
#
# The chart is rendered the way the deploy renders it (scripts/deploy.sh): values.yaml, values-ENV.yaml and the
# value "image" (the full image reference; the chart must require it, never default it).
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib/envs.sh
source scripts/lib/envs.sh
# shellcheck source=scripts/lib/install-helm.sh
source scripts/lib/install-helm.sh

app="${1:?usage: chart-check.sh APP}"
chart="apps/${app}/chart"
if [ ! -d "${chart}" ]; then
  if [ -f "apps/${app}/argocd.yaml" ]; then echo "FAIL: apps/${app}/argocd.yaml needs apps/${app}/chart (an ArgoCD app is deployed from a chart)" >&2; else echo "FAIL: ${chart} not found" >&2; fi
  exit 1
fi
install_helm >/dev/null

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT
failures=0
fail() { echo "FAIL: $*" >&2; failures=$((failures + 1)); }

# What the deploy accounts may create (README), plus the CloudNativePG Cluster.
allowed_kinds="Deployment StatefulSet Service ConfigMap PersistentVolumeClaim Ingress HorizontalPodAutoscaler Job Cluster"
image="ghcr.io/zulhardy-lab/${app}:sha-0000000000000000000000000000000000000000"

# An app deployed by ArgoCD (apps/APP/argocd.yaml): the file says exactly "app: APP" (the ApplicationSet takes the name
# from the folder, so the file only has to exist, but anything else in it would suggest it configures something), it is
# never next to deploy.disabled (that stops the push pipeline, not ArgoCD), and every object of its chart carries
# argocd.argoproj.io/sync-options: Prune=false (ArgoCD never deletes it, even if a person ticks Prune in a manual sync).
argocd=0
if [ -f "apps/${app}/argocd.yaml" ]; then
  argocd=1
  if [ "$(grep -vE '^[[:space:]]*(#|$)' "apps/${app}/argocd.yaml" | tr -d '\r')" != "app: ${app}" ]; then
    fail "apps/${app}/argocd.yaml must contain exactly 'app: ${app}'"
  fi
  if [ -f "apps/${app}/deploy.disabled" ]; then
    fail "apps/${app} has argocd.yaml and deploy.disabled: ArgoCD would still deploy it (delete argocd.yaml to stop it)"
  fi
fi
if [ -d "apps/${app}/k8s" ]; then fail "apps/${app} has both k8s/ and chart/ (use one)"; fi
chart_name="$(sed -n 's/^name:[[:space:]]*//p' "${chart}/Chart.yaml" | head -1)"
[ "${chart_name}" = "${app}" ] || fail "chart name '${chart_name}' in ${chart}/Chart.yaml must equal the folder name '${app}'"

for env in uat prd; do
  values=("-f" "${chart}/values.yaml" "-f" "${chart}/values-${env}.yaml")
  if [ ! -f "${chart}/values-${env}.yaml" ]; then fail "${chart}/values-${env}.yaml is missing"; continue; fi

  helm lint "${chart}" "${values[@]}" --set-string "image=${image}" > "${work}/lint.out" 2>&1 \
    || { cat "${work}/lint.out" >&2; fail "helm lint failed (${env})"; }

  out="${work}/render-${env}.yaml"
  if ! helm template "${app}" "${chart}" "${values[@]}" --set-string "image=${image}" > "${out}" 2> "${work}/render.err"; then
    cat "${work}/render.err" >&2
    fail "helm template failed (${env})"
    continue
  fi

  # Kinds: only what the deploy accounts may create; never a Secret (no secret values in Git).
  while read -r kind; do
    case " ${allowed_kinds} " in *" ${kind} "*) ;; *) fail "kind ${kind} is not allowed in a chart (${env})" ;; esac
  done < <(sed -n 's/^kind:[[:space:]]*//p' "${out}" | sort -u)
  if grep -qE '^kind:[[:space:]]*Secret$' "${out}"; then
    fail "renders a Secret (${env}): a chart holds no Secret; use one the platform or an operator creates"
  fi
  if grep -qE '^[[:space:]]*namespace:' "${out}"; then
    fail "renders a namespace: line (${env}): the deploy chooses the namespace"
  fi
  if grep -qE 'APP_(IMAGE|INGRESS_HOST|ENV|NAME)' "${out}"; then
    fail "renders an APP_ placeholder (${env}): charts use values, not placeholders"
  fi
  if grep -qE '^[[:space:]]*(nodeSelector|nodeName):' "${out}"; then
    fail "renders a nodeSelector or nodeName (${env}): nothing is pinned to a node"
  fi

  if [ "${argocd}" = 1 ]; then
    awk '
      function end_doc() { if (kind != "" && !pruned) printf "%s\n", kind; kind = ""; pruned = 0; meta = 0 }
      /^---/ { end_doc(); next }
      /^kind: / { kind = $2 }
      /^metadata:/ { meta = 1; next }
      /^[^ #]/ { meta = 0 }
      meta && /^[[:space:]]+argocd\.argoproj\.io\/sync-options:.*Prune=false/ { pruned = 1 }
      END { end_doc() }' "${out}" > "${work}/prune.out"
    while read -r kind; do
      fail "${kind} has no metadata annotation argocd.argoproj.io/sync-options: Prune=false (${env}): an ArgoCD app's objects are never pruned"
    done < "${work}/prune.out"
  fi

  # Every Deployment: at least 2 replicas (unless a HorizontalPodAutoscaler decides) and spread over the workers.
  has_hpa=0; if grep -qE '^kind:[[:space:]]*HorizontalPodAutoscaler$' "${out}"; then has_hpa=1; fi
  awk -v hpa="${has_hpa}" '
    function end_doc() {
      if (kind == "Deployment") {
        if (!hpa && (replicas == "" || replicas + 0 < 2)) printf "REPLICAS %s\n", name
        if (!(spread_key && spread_when)) printf "SPREAD %s\n", name
      }
      kind = ""; name = ""; replicas = ""; spread_key = 0; spread_when = 0
    }
    /^---/ { end_doc(); next }
    /^kind: / { kind = $2 }
    /^  name: / && name == "" { name = $2 }
    /^  replicas: / { replicas = $2 }
    /topologyKey: kubernetes.io\/hostname/ { spread_key = 1 }
    /whenUnsatisfiable: DoNotSchedule/ { spread_when = 1 }
    END { end_doc() }' "${out}" > "${work}/deployments.out"
  while read -r problem name; do
    case "${problem}" in
      REPLICAS) fail "Deployment ${name} has fewer than 2 replicas (${env}), and no HorizontalPodAutoscaler decides" ;;
      SPREAD) fail "Deployment ${name} has no topologySpreadConstraints on kubernetes.io/hostname with DoNotSchedule (${env})" ;;
    esac
  done < "${work}/deployments.out"

  # The smoke test and the Ingress use the host from scripts/lib/envs.sh.
  want_host="$(env_host "${app}" "${env}")"
  while read -r host; do
    host="${host//\"/}"
    [ "${host}" = "${want_host}" ] || fail "Ingress host '${host}' (${env}) must be '${want_host}' (scripts/lib/envs.sh)"
  done < <(sed -n 's/^[[:space:]-]*host:[[:space:]]*//p' "${out}")
done

# Fail closed: an app with an image of its own must not render without being given one.
if [ -f "apps/${app}/app/Dockerfile" ] && [ -f "${chart}/values-uat.yaml" ]; then
  if helm template "${app}" "${chart}" -f "${chart}/values.yaml" -f "${chart}/values-uat.yaml" > /dev/null 2>&1; then
    fail "renders without image: 'image' must be required in the chart and have no default"
  fi
fi

[ "${failures}" -eq 0 ] || { echo "${failures} problem(s) in ${chart}" >&2; exit 1; }
echo "${chart}: all checks passed."

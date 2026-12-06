#!/usr/bin/env bash
# deploy.sh APP ENV -> applies apps/APP/k8s/NN-*.yaml (numbered files only, in order) to namespace APP-ENV
# (ENV = uat or prd), then waits until every CloudNativePG Cluster in it is Ready and every Deployment and
# StatefulSet is healthy (Clusters first: an app's pods usually can't start before their database).
#
# Works with any kubeconfig: yours (admin) or the pipeline's 10-minute deployer token.
# Placeholders replaced in the manifests:
#   APP_IMAGE          -> image built for this commit (or the APP_IMAGE environment variable, if set)
#   APP_INGRESS_HOST   -> uat: APP.192.168.0.120.nip.io   prd: APP.192.168.0.121.nip.io (floating IPs, lib/envs.sh)
#                         (or the APP_INGRESS_HOST environment variable; see scripts/lib/envs.sh)
#   APP_ENV            -> uat or prd (lets manifests differ per environment if ever needed)
#   APP_NAME           -> the app's folder name (apps/APP), so a copied app needs no renaming in k8s/
# An app with a Helm chart (apps/APP/chart instead of k8s/) is rendered with "helm template" instead: values.yaml and
# values-ENV.yaml, plus the values "image" and "ingress.host" (the same two things the placeholders carry), and the
# result is applied to the same namespace. The chart has no placeholders (scripts/chart-check.sh).
# Optional: SKIP_INGRESS=1 skips files with "ingress" in their name (a chart: leaves out the rendered Ingress).
# Before the manifests, Secrets listed in apps/APP/generated-secrets are created with random values if missing
# (scripts/lib/generated-secrets.sh); existing ones are kept.
set -euo pipefail
cd "$(dirname "$0")/.."
# shellcheck source=scripts/lib/envs.sh
source scripts/lib/envs.sh
# shellcheck source=scripts/lib/generated-secrets.sh
source scripts/lib/generated-secrets.sh
# shellcheck source=scripts/lib/install-helm.sh
source scripts/lib/install-helm.sh
app="${1:?usage: deploy.sh APP uat|prd}"
env="${2:?usage: deploy.sh APP uat|prd}"
env_check "${env}"
ns="${app}-${env}"
dir="apps/${app}/k8s"
chart="apps/${app}/chart"
[ -d "${dir}" ] || [ -d "${chart}" ] || { echo "${dir} (or ${chart}) not found" >&2; exit 1; }
if [ -f "apps/${app}/argocd.yaml" ]; then
  echo "apps/${app} is deployed by ArgoCD (apps/${app}/argocd.yaml): never apply it from here (UAT would undo it, PRD would turn OutOfSync)" >&2
  exit 1
fi
[ ! -d "${dir}" ] || [ ! -d "${chart}" ] || { echo "apps/${app} has both k8s/ and chart/ (use one)" >&2; exit 1; }

image="${APP_IMAGE:-}"
if [ -z "${image}" ] && [ -f "apps/${app}/app/Dockerfile" ]; then
  image="$(scripts/image-tag.sh "${app}")"
fi
host="${APP_INGRESS_HOST:-$(env_host "${app}" "${env}")}"

# The namespace (labelled with its app and environment) is created by onboarding (the homelab repo's scripts/onboard-app.sh,
# run by the apps pipeline's "onboarded" job as app-onboarder), never here: the pipeline's deployer can't create or
# change namespaces, and "kubectl apply" fails if it's missing.

if [ -d "${chart}" ]; then
  install_helm > /dev/null
  # Rendered first, into a variable: a chart that fails to render (e.g. no image) stops here, before anything is applied.
  rendered="$(helm template "${app}" "${chart}" -n "${ns}" -f "${chart}/values.yaml" -f "${chart}/values-${env}.yaml" \
    --set-string "image=${image}" --set-string "ingress.host=${host}")"
  if [ "${SKIP_INGRESS:-0}" = "1" ]; then
    echo "skip the Ingress"
    rendered="$(printf '%s\n' "${rendered}" | awk '
      function flush() { if (doc != "" && doc !~ /(^|\n)kind: Ingress\n/) printf "---\n%s", doc; doc = "" }
      /^---$/ { flush(); next }
      { doc = doc $0 "\n" }
      END { flush() }')"
  fi
  echo "Deploying ${app} to ${env} (namespace ${ns})${image:+ with ${image}}"
  create_generated_secrets "${app}" "${ns}"
  printf '%s\n' "${rendered}" | kubectl apply -n "${ns}" -f -
else
  shopt -s nullglob
  files=("${dir}"/[0-9][0-9]-*.yaml)
  [ "${#files[@]}" -gt 0 ] || { echo "No numbered manifests (NN-name.yaml) in ${dir}" >&2; exit 1; }

  echo "Deploying ${app} to ${env} (namespace ${ns})${image:+ with ${image}}"
  create_generated_secrets "${app}" "${ns}"
  for f in "${files[@]}"; do
    case "${f}" in *ingress*) if [ "${SKIP_INGRESS:-0}" = "1" ]; then echo "skip ${f}"; continue; fi ;; esac
    sed -e "s|APP_IMAGE|${image}|g" -e "s|APP_INGRESS_HOST|${host}|g" -e "s|APP_ENV|${env}|g" -e "s|APP_NAME|${app}|g" "${f}" \
      | kubectl apply -n "${ns}" -f -
  done
fi

# A Cluster (postgresql.cnpg.io) is Ready once its primary and standbys are up; the first one takes a few minutes
# (initdb, then a copy to each standby). 300 s keeps the whole deploy inside the pipeline's 10-minute token.
# Without the CloudNativePG CRD the "get" fails and nothing is waited for.
for obj in $(kubectl -n "${ns}" get clusters.postgresql.cnpg.io -o name 2>/dev/null); do
  kubectl -n "${ns}" wait "${obj}" --for=condition=Ready --timeout=300s
done
for kind in deployment statefulset; do
  for obj in $(kubectl -n "${ns}" get "${kind}" -o name 2>/dev/null); do
    kubectl -n "${ns}" rollout status "${obj}" --timeout=180s
  done
done
echo "Deployed ${app} to ${env}. Ingress host (if the app has one): ${host}"

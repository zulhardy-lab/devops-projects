# shellcheck shell=bash
# Sourced. install_helm -> puts a verified Helm binary on PATH (in $RUNNER_TEMP or /tmp).
#
# Same approach as install-trivy.sh: one specific release downloaded straight from get.helm.sh and checked against
# a SHA-256 recorded here, never a "latest" or a third-party install action.
# The version is the Helm that ArgoCD v3.6.4 bundles (its hack/tool-versions.sh: HELM_VERSION=4.3.2), so a chart
# renders the same here, in the push deploy and in ArgoCD. When ArgoCD is upgraded, check that file again.
HELM_VERSION="4.3.2" # released 2026-11-13
HELM_SHA256="d1c0278d46beab79582d7e50f5b3dc206944ba8e577cde618513fd07daa53983" # helm-v4.3.2-linux-amd64.tar.gz (get.helm.sh .sha256sum, 20 MB)

install_helm() {
  if command -v helm >/dev/null && helm version --short 2>/dev/null | grep -q "^v${HELM_VERSION}"; then
    return 0
  fi
  local dir="${RUNNER_TEMP:-/tmp}/helm-${HELM_VERSION}"
  if [ ! -x "${dir}/helm" ]; then
    mkdir -p "${dir}"
    local tgz="${dir}/helm.tar.gz"
    curl -sSfL --max-time 300 -o "${tgz}" \
      "https://get.helm.sh/helm-v${HELM_VERSION}-linux-amd64.tar.gz"
    echo "${HELM_SHA256}  ${tgz}" | sha256sum -c - >/dev/null || { echo "Helm checksum mismatch, refusing to run it." >&2; return 1; }
    tar -xzf "${tgz}" -C "${dir}" --strip-components=1 linux-amd64/helm
    rm -f "${tgz}"
  fi
  export PATH="${dir}:${PATH}"
  helm version --short
}

#!/usr/bin/env bash
# Tests for scripts/lib/install-helm.sh, with a fake curl (no network).
#   bash scripts/tests/install-helm-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}
matches() { [[ "$1" =~ $2 ]]; }

# shellcheck source=scripts/lib/install-helm.sh
source "${repo}/scripts/lib/install-helm.sh"
check "HELM_VERSION looks like a version" matches "${HELM_VERSION}" '^[0-9]+\.[0-9]+\.[0-9]+$'
check "HELM_SHA256 looks like a sha256" matches "${HELM_SHA256}" '^[0-9a-f]{64}$'

# Fake curl: copies ${FAKE_DOWNLOAD} to the file named after -o, and logs the URL.
mkdir -p "${work}/bin"
cat > "${work}/bin/curl" <<'FAKE'
#!/usr/bin/env bash
out=""; url=""
while [ "$#" -gt 0 ]; do
  case "$1" in -o) out="$2"; shift ;; http*) url="$1" ;; esac
  shift
done
echo "${url}" >> "${FAKE_LOG}"
cp "${FAKE_DOWNLOAD}" "${out}"
FAKE
chmod +x "${work}/bin/curl"
export FAKE_LOG="${work}/curl.log"

# A download that is not Helm: must be refused
echo "not helm" > "${work}/bad.tgz"
set +e
( export PATH="${work}/bin:${PATH}" RUNNER_TEMP="${work}/tmp-bad" FAKE_DOWNLOAD="${work}/bad.tgz"
  mkdir -p "${RUNNER_TEMP}"
  # shellcheck source=scripts/lib/install-helm.sh
  source "${repo}/scripts/lib/install-helm.sh"
  install_helm ) > "${work}/bad.out" 2>&1
bad_status=$?
set -e
check "a download with the wrong checksum is refused" test "${bad_status}" -ne 0
check "the refusal says why" grep -qF "Helm checksum mismatch, refusing to run it." "${work}/bad.out"
check "no helm binary is left behind" test ! -e "${work}/tmp-bad/helm-${HELM_VERSION}/helm"
check "the download came from get.helm.sh at the pinned version" \
  grep -qF "https://get.helm.sh/helm-v${HELM_VERSION}-linux-amd64.tar.gz" "${work}/curl.log"

# A download whose checksum matches: helm is extracted and put first on PATH
mkdir -p "${work}/pkg/linux-amd64"
printf '#!/usr/bin/env bash\necho "v%s+gfake"\n' "${HELM_VERSION}" > "${work}/pkg/linux-amd64/helm"
chmod +x "${work}/pkg/linux-amd64/helm"
tar -czf "${work}/good.tgz" -C "${work}/pkg" linux-amd64
good_sha="$(sha256sum "${work}/good.tgz" | cut -d' ' -f1)"
set +e
( export PATH="${work}/bin:${PATH}" RUNNER_TEMP="${work}/tmp-good" FAKE_DOWNLOAD="${work}/good.tgz"
  mkdir -p "${RUNNER_TEMP}"
  # shellcheck source=scripts/lib/install-helm.sh
  source "${repo}/scripts/lib/install-helm.sh"
  HELM_SHA256="${good_sha}"
  install_helm
  [ "$(command -v helm)" = "${RUNNER_TEMP}/helm-${HELM_VERSION}/helm" ] ) > "${work}/good.out" 2>&1
good_status=$?
set -e
check "a download with the right checksum installs helm first on PATH" test "${good_status}" -eq 0

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All install-helm checks passed."

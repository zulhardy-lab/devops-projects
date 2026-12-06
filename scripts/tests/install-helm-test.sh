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

# The install runs in a small script with its own environment (so nothing leaks into this test)
cat > "${work}/run-install.sh" <<'RUN'
#!/usr/bin/env bash
set -euo pipefail
source "${REPO}/scripts/lib/install-helm.sh"
if [ -n "${OVERRIDE_SHA256:-}" ]; then HELM_SHA256="${OVERRIDE_SHA256}"; fi
install_helm
[ -z "${EXPECT_ON_PATH:-}" ] || [ "$(command -v helm)" = "${RUNNER_TEMP}/helm-${HELM_VERSION}/helm" ]
RUN

# A download that is not Helm: must be refused
echo "not helm" > "${work}/bad.tgz"
mkdir -p "${work}/tmp-bad"
set +e
env PATH="${work}/bin:${PATH}" RUNNER_TEMP="${work}/tmp-bad" FAKE_DOWNLOAD="${work}/bad.tgz" REPO="${repo}" \
  bash "${work}/run-install.sh" > "${work}/bad.out" 2>&1
bad_status=$?
set -e
check "a download with the wrong checksum is refused" test "${bad_status}" -ne 0
check "the refusal says why" grep -qF "Helm checksum mismatch, refusing to run it." "${work}/bad.out"
check "no helm binary is left behind" test ! -e "${work}/tmp-bad/helm-${HELM_VERSION}/helm"
check "the download came from get.helm.sh at the pinned version" \
  grep -qF "https://get.helm.sh/helm-v${HELM_VERSION}-linux-amd64.tar.gz" "${work}/curl.log"

# A download whose checksum matches: helm is extracted and put first on PATH
mkdir -p "${work}/pkg/linux-amd64" "${work}/tmp-good"
printf '#!/usr/bin/env bash\necho "v%s+gfake"\n' "${HELM_VERSION}" > "${work}/pkg/linux-amd64/helm"
chmod +x "${work}/pkg/linux-amd64/helm"
tar -czf "${work}/good.tgz" -C "${work}/pkg" linux-amd64
good_sha="$(sha256sum "${work}/good.tgz" | cut -d' ' -f1)"
set +e
env PATH="${work}/bin:${PATH}" RUNNER_TEMP="${work}/tmp-good" FAKE_DOWNLOAD="${work}/good.tgz" REPO="${repo}" \
  OVERRIDE_SHA256="${good_sha}" EXPECT_ON_PATH=1 bash "${work}/run-install.sh" > "${work}/good.out" 2>&1
good_status=$?
set -e
check "a download with the right checksum installs helm first on PATH" test "${good_status}" -eq 0

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All install-helm checks passed."

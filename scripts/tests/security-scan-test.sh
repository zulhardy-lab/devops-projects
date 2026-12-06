#!/usr/bin/env bash
# Tests for scripts/security-scan.sh with a fake trivy (no scan, no network): every repo-scan call that looks for
# misconfigurations must give Trivy placeholder values for the Helm charts. Without them a chart that requires
# "image" fails to render inside Trivy, and Trivy then skips the chart instead of scanning it.
#   bash scripts/tests/security-scan-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}

# shellcheck source=scripts/lib/install-trivy.sh
source "${repo}/scripts/lib/install-trivy.sh"

# Fake trivy: answers --version like the pinned release (so no download), logs every other call.
mkdir -p "${work}/bin"
cat > "${work}/bin/trivy" <<'FAKE'
#!/usr/bin/env bash
if [ "${1:-}" = "--version" ]; then echo "Version: ${FAKE_TRIVY_VERSION}"; exit 0; fi
echo "$*" >> "${FAKE_LOG}"
FAKE
chmod +x "${work}/bin/trivy"
export FAKE_LOG="${work}/trivy.log" FAKE_TRIVY_VERSION="${TRIVY_VERSION}"
: > "${FAKE_LOG}"

check "repo scan runs" env PATH="${work}/bin:${PATH}" bash "${repo}/scripts/security-scan.sh" repo

# Every "trivy fs" call that scans for misconfigurations carries the placeholders
misconfig_calls() { grep -E '^fs .*misconfig' "${FAKE_LOG}"; }
has_placeholders() {
  local line
  while IFS= read -r line; do
    [[ "${line}" == *"--helm-set image="* && "${line}" == *"--helm-set ingress.host="* ]] || { echo "missing in: ${line}" >&2; return 1; }
  done < <(misconfig_calls)
}
check "there are misconfiguration calls to check" test "$(misconfig_calls | wc -l)" -ge 2
check "every misconfiguration call gives Trivy placeholder image and host values" has_placeholders
other_gates_untouched() { ! grep -E '^fs .*--scanners (secret|vuln) ' "${FAKE_LOG}" | grep -q -- "--helm-set"; }
check "the secret and vulnerability gates are left as they were" other_gates_untouched

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All security-scan checks passed."

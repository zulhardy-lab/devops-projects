#!/usr/bin/env bash
# Tests for scripts/lib/generated-secrets.sh, with a fake kubectl (no cluster needed).
#   bash scripts/tests/generated-secrets-test.sh
set -euo pipefail

repo="$(cd "$(dirname "$0")/../.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

# Fake kubectl: logs its arguments and stdin; FAKE_MODE=ok|exists|fail decides the answer.
mkdir -p "${work}/bin"
cat > "${work}/bin/kubectl" <<'FAKE'
#!/usr/bin/env bash
{ printf 'ARGS %s\n' "$*"; printf 'STDIN %s\n' "$(cat)"; } >> "${FAKE_LOG}"
case "${FAKE_MODE:-ok}" in
  ok) echo "secret/${6} created" ;;
  exists) echo "error: failed to create secret secrets \"${6}\" already exists" >&2; exit 1 ;;
  *) echo "error: secrets is forbidden: User cannot create resource" >&2; exit 1 ;;
esac
FAKE
chmod +x "${work}/bin/kubectl"
export PATH="${work}/bin:${PATH}" FAKE_LOG="${work}/kubectl.log"

failures=0
check() {  # check NAME COMMAND...: run COMMAND, count a failure if it fails
  local name="$1"; shift
  if "$@"; then echo "ok   ${name}"; else echo "FAIL ${name}"; failures=$((failures + 1)); fi
}

# run_case MODE FILE_CONTENT -> runs create_generated_secrets for app "demo" in namespace demo-uat in a scratch
# repo; leaves its output in ${work}/out and its status in ${work}/status.
run_case() {
  local mode="$1" content="$2"
  rm -rf "${work}/repo" && mkdir -p "${work}/repo/apps/demo"
  [ -z "${content}" ] || printf '%s\n' "${content}" > "${work}/repo/apps/demo/generated-secrets"
  : > "${FAKE_LOG}"
  set +e
  ( cd "${work}/repo" && FAKE_MODE="${mode}" bash -c \
      "set -euo pipefail; source '${repo}/scripts/lib/generated-secrets.sh'; create_generated_secrets demo demo-uat" ) \
    > "${work}/out" 2>&1
  echo $? > "${work}/status"
  set -e
}
status() { [ "$(cat "${work}/status")" = "$1" ]; }
logged() { grep -qE -- "$1" "${FAKE_LOG}"; }
not_logged() { ! grep -qE -- "$1" "${FAKE_LOG}"; }
output_has() { grep -qE -- "$1" "${work}/out"; }
value_not_in_output() {
  local value; value="$(sed -n 's/^STDIN //p' "${FAKE_LOG}" | head -1)"
  [ -n "${value}" ] && ! grep -qF -- "${value}" "${work}/out"
}

run_case ok $'# database password\n\ndemo-db password\ndemo-api token'
check "creates every listed secret" status 0
check "  first secret, key from stdin" logged '^ARGS -n demo-uat create secret generic demo-db --from-file=password=/dev/stdin$'
check "  second secret" logged '^ARGS -n demo-uat create secret generic demo-api --from-file=token=/dev/stdin$'
check "  value is 48 hex characters" logged '^STDIN [0-9a-f]{48}$'
check "  value never printed" value_not_in_output
check "  the two values differ" bash -c "[ \"\$(sed -n 's/^STDIN //p' '${FAKE_LOG}' | sort -u | wc -l)\" -eq 2 ]"

run_case exists 'demo-db password'
check "existing secret is kept" status 0
check "  says so" output_has 'demo-db already exists in demo-uat: kept'

run_case fail 'demo-db password'
check "other kubectl error fails the deploy" status 1
check "  shows kubectl's error" output_has 'forbidden'

run_case ok 'Demo_DB password'
check "invalid secret name is refused" status 1
check "  before calling kubectl" not_logged 'ARGS'

run_case ok 'demo-db pass/word'
check "invalid key is refused" status 1

run_case ok 'demo-db'
check "missing key is refused" status 1

run_case ok ''
check "no generated-secrets file: nothing to do" status 0
check "  kubectl not called" not_logged 'ARGS'

[ "${failures}" -eq 0 ] || { echo "${failures} check(s) failed" >&2; exit 1; }
echo "All generated-secrets checks passed."

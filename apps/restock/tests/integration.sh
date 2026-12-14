#!/usr/bin/env bash
# Integration test: talks to a RUNNING instance over HTTP.
#   integration.sh BASE_URL [HOST_HEADER]
# Used before deploy (against the freshly built container, which runs without a database or a manager password)
# and after deploy (smoke test through the Ingress). It never logs in: the pipeline cannot read the password.
set -euo pipefail
base="${1:?usage: integration.sh BASE_URL [HOST_HEADER]}"
host="${2:-}"
jar="$(mktemp)"
trap 'rm -f "${jar}"' EXIT
curl_args=(-sS --max-time 15 -b "${jar}" -c "${jar}")
[ -n "${host}" ] && curl_args+=(-H "Host: ${host}")

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== GET /healthz"
result="$(curl "${curl_args[@]}" -w ' %{http_code} %{content_type}' "${base}/healthz")"
[[ "${result}" == *'"status":"ok"'*" 200 application/json"* ]] || fail "/healthz returned '${result}'"

echo "== GET /readyz"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/readyz")"
[ "${code}" = "200" ] || fail "/readyz returned ${code}, expected 200"

echo "== GET / redirects to the login page"
headers="$(curl "${curl_args[@]}" -o /dev/null -D - "${base}/")"
[[ "${headers}" == *" 302"* ]] || fail "/ did not return 302"
grep -qi '^location: .*/login' <<<"${headers}" || fail "/ did not redirect to /login"

echo "== GET /login is an HTML form with a CSRF token"
# Read the whole page first: piping curl into `grep -q` fails under pipefail when grep stops early.
headers="$(curl "${curl_args[@]}" -o /dev/null -D - "${base}/login")"
[[ "${headers}" == *" 200"* ]] || fail "/login did not return 200"
[[ "${headers,,}" == *"content-type: text/html"* ]] || fail "/login is not HTML"
page="$(curl "${curl_args[@]}" "${base}/login")"
[[ "${page}" == *'name="csrf_token"'* ]] || fail "/login has no csrf_token field"

echo "== POST /login without a CSRF token is refused (sent back to the login page)"
headers="$(curl "${curl_args[@]}" -o /dev/null -D - -d "password=anything" "${base}/login")"
code="$(head -n 1 <<<"${headers}" | awk '{print $2}')"
location="$(grep -i '^location:' <<<"${headers}" | tr -d '\r' | awk '{print $2}' || true)"
if [ "${code}" != "302" ] || [[ "${location}" != */login ]]; then
  fail "POST /login without CSRF token returned ${code} to '${location}', expected 302 to /login"
fi

echo "== GET /does-not-exist goes to the login page first"
headers="$(curl "${curl_args[@]}" -o /dev/null -D - "${base}/does-not-exist")"
[[ "${headers}" == *" 302"* ]] || fail "unknown path did not return 302"
grep -qi '^location: .*/login' <<<"${headers}" || fail "unknown path did not redirect to /login"

echo "PASS"

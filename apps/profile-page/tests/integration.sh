#!/usr/bin/env bash
# Integration test: talks to a RUNNING instance over HTTP.
#   integration.sh BASE_URL [HOST_HEADER]
# Used before deploy (against the freshly built container) and after deploy (smoke test through the Ingress).
set -euo pipefail
base="${1:?usage: integration.sh BASE_URL [HOST_HEADER]}"
host="${2:-}"
curl_args=(-sS --max-time 15)
[ -n "${host}" ] && curl_args+=(-H "Host: ${host}")

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== GET /"
result="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code} %{content_type}' "${base}/")"
[[ "${result}" == "200 text/html"* ]] || fail "/ returned '${result}', expected a web page"

echo "== GET /login"
result="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code} %{content_type}' "${base}/login")"
[[ "${result}" == "200 text/html"* ]] || fail "/login returned '${result}', expected a web page"

echo "== POST /login without a CSRF token is refused"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' -d 'username=x&password=y' "${base}/login")"
[ "${code}" = "400" ] || fail "forged POST returned ${code}, expected 400"

echo "== GET /does-not-exist"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/does-not-exist")"
[ "${code}" = "404" ] || fail "unknown path returned ${code}, expected 404"

echo "PASS"

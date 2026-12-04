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

echo "== GET /healthz"
result="$(curl "${curl_args[@]}" -w ' %{http_code} %{content_type}' "${base}/healthz")"
[[ "${result}" == *'"status":"ok"'*" 200 application/json"* ]] || fail "/healthz returned '${result}'"

echo "== GET /does-not-exist"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/does-not-exist")"
[ "${code}" = "404" ] || fail "unknown path returned ${code}, expected 404"

echo "PASS"

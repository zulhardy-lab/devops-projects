#!/usr/bin/env bash
# Integration test for dreadnought: talks to a RUNNING instance over HTTP.
#   integration.sh BASE_URL [HOST_HEADER]
# Used before deploy (against the freshly built container) and after deploy (smoke test through the Ingress).
set -euo pipefail
base="${1:?usage: integration.sh BASE_URL [HOST_HEADER]}"
host="${2:-}"
curl_args=(-sS --max-time 15)
[ -n "${host}" ] && curl_args+=(-H "Host: ${host}")

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== GET /healthz"
[ "$(curl "${curl_args[@]}" "${base}/healthz")" = "ok" ] || fail "/healthz did not return 'ok'"

echo "== GET /"
page="$(curl "${curl_args[@]}" "${base}/")"
[[ "${page}" == *"<title>The Dreadnought"* ]] || fail "/ did not return the game page"

echo "== Game files"
for file in app.css js/ui.js js/rules.js js/cards.js; do
  code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/${file}")"
  [ "${code}" = "200" ] || fail "/${file} returned ${code}"
done
type="$(curl "${curl_args[@]}" -o /dev/null -w '%{content_type}' "${base}/js/ui.js")"
[[ "${type}" == text/javascript* ]] || fail "/js/ui.js is served as '${type}'"

echo "== GET /does-not-exist"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/does-not-exist")"
[ "${code}" = "404" ] || fail "unknown path returned ${code}, expected 404"

echo "PASS"

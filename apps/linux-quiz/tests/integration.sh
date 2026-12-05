#!/usr/bin/env bash
# Integration test: talks to a RUNNING instance over HTTP.
#   integration.sh BASE_URL [HOST_HEADER]
# Used before deploy (against the freshly built container, which runs without a database) and after deploy
# (smoke test through the Ingress). Every request sends X-LTQ-Synthetic: 1, so the visitor it creates is marked
# as a test user.
set -euo pipefail
base="${1:?usage: integration.sh BASE_URL [HOST_HEADER]}"
host="${2:-}"
jar="$(mktemp)"
trap 'rm -f "${jar}"' EXIT
curl_args=(-sS --max-time 15 -b "${jar}" -c "${jar}" -H "X-LTQ-Synthetic: 1")
[ -n "${host}" ] && curl_args+=(-H "Host: ${host}")
slug="memory-slow-website"

fail() { echo "FAIL: $*" >&2; exit 1; }

echo "== GET /healthz"
result="$(curl "${curl_args[@]}" -w ' %{http_code} %{content_type}' "${base}/healthz")"
[[ "${result}" == *'"status":"ok"'*" 200 application/json"* ]] || fail "/healthz returned '${result}'"

echo "== GET / sets the guest cookie"
headers="$(curl "${curl_args[@]}" -o /dev/null -D - "${base}/")"
[[ "${headers}" == *" 200"* ]] || fail "/ did not return 200"
[[ "${headers,,}" == *"content-type: text/html"* ]] || fail "/ is not HTML"
grep -qi '^set-cookie: ltq_id=.*httponly' <<<"${headers}" || fail "/ did not set an HttpOnly ltq_id cookie"

echo "== GET /questions lists ${slug}"
# Read the whole page first: piping curl into `grep -q` fails under pipefail when grep stops early on a big page.
page="$(curl "${curl_args[@]}" "${base}/questions")"
[[ "${page}" == *"/play/${slug}?mode=study"* ]] || fail "/questions does not list ${slug}"

echo "== POST without a CSRF token is refused"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' -d "attempt_id=1&answer=free%20-h" "${base}/play/${slug}/submit")"
[ "${code}" = "400" ] || fail "POST without CSRF token returned ${code}, expected 400"

echo "== Study round-trip"
page="$(curl "${curl_args[@]}" "${base}/play/${slug}?mode=study")"
token="$(sed -n 's/.*name="csrf_token" value="\([^"]*\)".*/\1/p' <<<"${page}" | head -1)"
attempt="$(sed -n 's/.*name="attempt_id" value="\([0-9]*\)".*/\1/p' <<<"${page}" | head -1)"
if [ -z "${token}" ] || [ -z "${attempt}" ]; then
  fail "question page has no CSRF token or attempt id"
fi
post() {
  curl "${curl_args[@]}" -H "Accept: application/json" --data-urlencode "csrf_token=${token}" \
    --data-urlencode "attempt_id=${attempt}" --data-urlencode "answer=$1" "${base}/play/${slug}/submit"
}
reply="$(post "ls")"
[[ "${reply}" =~ \"correct\":\ ?false ]] || fail "wrong answer 'ls' got '${reply:0:200}'"
reply="$(post "free -h")"
[[ "${reply}" =~ \"correct\":\ ?true ]] || fail "right answer 'free -h' got '${reply:0:200}'"
[[ "${reply}" =~ \"points\":\ ?150 ]] || fail "right answer did not earn 150 points: '${reply:0:200}'"

echo "== GET /does-not-exist"
code="$(curl "${curl_args[@]}" -o /dev/null -w '%{http_code}' "${base}/does-not-exist")"
[ "${code}" = "404" ] || fail "unknown path returned ${code}, expected 404"

echo "PASS"

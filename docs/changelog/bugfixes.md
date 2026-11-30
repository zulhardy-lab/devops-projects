# Bug Fixes

## Open Issues

### Security

### DevOps

### Documentation and governance

## Fixed Issues

### DevOps

#### Smoke test fails on an app's first deploy (`GET /healthz did not return 'ok'`)

- **Problem:** in `apps` run 46367131648, hpa-demo's first deploys to DEV and PRD succeeded (rollout OK) but the
  smoke test failed with `GET /healthz did not return 'ok'`. A re-run of DEV passed with no change.
- **Root cause:** the readiness wait in `scripts/ci-apps.sh` (`deploy`, smoke-test section) stopped on *any* HTTP
  response. Until Traefik has loaded a new Ingress it serves its own 404 for that host, so on a first deploy the wait
  ended at once and `tests/integration.sh` hit the 404 page.
- **Fix:** the wait now loops until the HTTP code is neither `000` (no connection) nor `404` (still 20 tries x 3 s),
  and the timeout message prints the last code.
- **Regression risk:** low. An app whose `/` legitimately returns 404 would now wait the full 60 s and fail the
  smoke test; such an app needs a route at `/` (or this check changed). Other codes (200, 3xx, 401, 5xx) end the
  wait as before and are then judged by `integration.sh`.


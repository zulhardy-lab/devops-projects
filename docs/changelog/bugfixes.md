# Bug Fixes

## Open Issues

### Security

### DevOps

### Documentation and governance

## Fixed Issues

### DevOps

#### hpa-demo's extra pods stay Pending when the autoscaler scales up

- **Problem:** in PRD, hpa-demo had 2 pods Running and 3 Pending (`0/3 nodes are available: 1 node(s) had untolerated
  taint(s), 2 node(s) didn't match pod topology spread constraints`).
- **Root cause:** the Deployment had a hard spread rule (`maxSkew: 1`, `DoNotSchedule`) on `kubernetes.io/hostname`.
  By default the scheduler counts tainted nodes as spread domains, so master01 (control-plane taint, no pods) counted
  as an empty node. The minimum stayed 0, so `maxSkew: 1` allowed only one pod per worker.
- **Fix:** keep `DoNotSchedule` and add `nodeTaintsPolicy: Honor` in `hpa-demo`, `template` and `dreadnought`. Only
  nodes a pod can run on are counted, so pods stay evenly spread over k8s01 and k8s02 (one on each at least) and can
  scale past 2. A down worker is tainted not-ready, so it is left out too and the survivor still gets the pods.
- **Regression risk:** low. Needs Kubernetes 1.26+ (cluster runs 1.37). The `ScheduleAnyway` that an earlier commit
  used would have unblocked scheduling but could put both pods on one worker after a restart.

#### A pull request that removes an app fails the `detect` check

- **Problem:** in the PR checks removing `apps/template-test`, `detect` failed with exit code 1 and no message, so
  `quality` failed too. `apps.yml` calls the same script, so the run after the merge would have failed as well.
- **Root cause:** in `scripts/changed-apps.sh push`, the loop ran `[ -d apps/NAME/k8s ] && echo NAME`. When the last
  changed app no longer existed, the loop returned 1, and `pipefail` / `set -e` ended the script after it had
  already printed the correct list.
- **Fix:** use `if`, so a missing folder is skipped without a failing status.
- **Regression risk:** low. Only the exit status changes; the list of apps is the same.

#### dreadnought's coverage test fails on the PR runner but passes locally

- **Problem:** in the first PR checks of `feat/dreadnought-demo`, the 2,000-run test in
  `apps/dreadnought/tests/rules.test.js` never reached the flood event (M02). It passed on the author's machine.
- **Root cause:** the random test player almost always repaired the coolant fault, so M02 depended on luck. It also
  shuffled orders with a random `sort()` comparator, whose number of calls differs between JavaScript engines, so
  each Node version played different runs.
- **Fix:** on even seeds the test player never orders the repair, and orders are picked without `sort()`.
- **Regression risk:** none for the game: only the test changed.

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

#### Smoke test still fails on a first PRD deploy after the 000/404 fix

- **Problem:** in a manual `apps` run for hpa-demo (both namespaces newly created), DEV passed but PRD's smoke test
  failed with `/healthz did not return 'ok'` 0.01 s after the rollout finished, although the app then worked.
- **Root cause:** the readiness wait stopped on any code other than 000 / 404. Right after a first deploy, Traefik
  can already have the route but not the new pod's endpoint, and answers with its own 5xx page (most likely 503;
  the code was not logged, so this is inferred from the timing). The wait took that as ready.
- **Fix:** keep waiting on 5xx too (still 20 tries x 3 s), and log the HTTP code the wait ended on.
- **Regression risk:** low. An app whose `/` keeps returning 5xx now fails after 60 s with that code in the message
  instead of at once in `integration.sh`.


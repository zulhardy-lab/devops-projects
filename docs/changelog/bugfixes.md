# Bug Fixes

## Open Issues

### Security

### DevOps

### Documentation and governance

## Fixed Issues

#### RestockR answered a sale of 0 with a server error (2026-12-19)
- **Problem:** recording a sale with a quantity of 0 or less (Stock, Record stock change) showed "Internal Server
  Error" instead of "A sale must be at least 1.". No stock changed. Found while adding waste to the same form.
- **Root cause:** the form's check raised `ValueError`. WTForms 3 only turns its own `ValidationError` into a message
  on the form; any other error ends the request. No test posted such a quantity.
- **Fix:** `blueprints/stock/forms.py` raises `ValidationError`. Test: `test_sale_below_one_is_a_form_error`.
- **Regression risk:** low; only the kind of error changed.

#### RestockR pages scrolled sideways on a phone (2026-12-18)
- **Problem:** at 375 px wide, the Stock page was 854 px wide, so the whole page (sidebar, banner, tiles) could be
  dragged sideways, not just the product table. Found by code review of the redesign before merge, measuring the
  page in a browser.
- **Root cause:** the hidden "Actions" column heading uses Bootstrap's `visually-hidden`, which is
  `position: absolute`. With no positioned parent, it escaped the table's scroll box (`.table-scroll`) and stretched
  the page to the table's full width.
- **Fix:** `.table-scroll` is `position: relative`, so the label stays inside the box that scrolls. Measured after the
  fix: every page fits 375 px. Test: `test_table_scroll_contains_hidden_labels`.
- **Regression risk:** low; CSS only, the table still scrolls inside its card.

#### Docs named the rebuilt database copy `-3` (2026-12-05)
- **Problem:** the docs said a copy lost with its worker comes back as a new instance numbered `-3`. In the UAT test
  (k8s01 shut down) the rebuild worked, but the new copy came back as `linux-quiz-pg-1` on k8s02, with a new volume,
  streaming as a synchronous standby. The name made it look as if the rebuild had not run.
- **Root cause:** the docs guessed the operator's naming; CloudNativePG 1.30 recreated the missing instance under its
  old name.
- **Fix:** `docs/agent-rules/apps-with-db-ha-rules.md` only says a new copy comes up on a free worker about 10 minutes after the worker went down, with no
  name or number. Check it by its worker and a new PVC, not by its name.
- **Regression risk:** none; documentation only.

### restock

Found by code review and fixed before the first release.

#### A restock test hung forever on PostgreSQL (2026-12-18)
- **Problem:** the first full run of the restock unit tests on PostgreSQL stopped at `test_app_uses_stored_key_without_env` and never finished. The two PostgreSQL-only tests had never run before this.
- **Root cause:** the test read `app_settings` through `db.session`, then called `db.drop_all()` in the same app context. The session's open transaction held a lock that the `DROP TABLE` (on another connection) waited for. SQLite takes no such lock, so the test passed there. Test-only; the app code was not affected.
- **Fix:** `tests/test_secret_key.py` calls `db.session.remove()` before `db.drop_all()`. The full suite then passed on PostgreSQL 17.6: 195 passed, 0 skipped, including the two PostgreSQL-only tests.
- **Regression risk:** none; test only.

#### PR lint failed on the smoke test script (2026-12-14)
- **Problem:** the PR's `lint` check (and so `quality`) failed: shellcheck SC2015 on `tests/integration.sh` line 41.
- **Root cause:** the CSRF check used `A && B || fail`, which shellcheck flags because `fail` could also run after `B`. shellcheck is not installed locally, so it first ran in CI.
- **Fix:** the check is an `if … then fail … fi`. The smoke test passed against a local server afterwards.
- **Regression risk:** none; same checks, same messages.

#### Login `next` could redirect off the site (2026-12-12)
- **Problem:** `/login?next=/<TAB>/evil.example` passed the check. Browsers strip the tab, so the redirect became `//evil.example`.
- **Root cause:** `safe_next` only checked for a leading `//`.
- **Fix:** `services/auth.py` `safe_next` rejects control characters and backslashes, and requires no scheme or host after `urlsplit`.
- **Regression risk:** low; odd `next` values now land on `/`.

#### CSV import could return 500 (2026-12-12)
- **Problem:** a stock value of over 4300 digits, or a field over the csv module's 131072-character limit, crashed the import.
- **Root cause:** `int()` has a digit limit and `csv.reader` raises `csv.Error`; neither was handled.
- **Fix:** `services/stock.py` checks the length before `int()`, and turns `csv.Error` into a normal "not a valid CSV" problem.
- **Regression risk:** low; only invalid files are affected.

#### A stock check could add a line to an order that had just been sent (2026-12-12)
- **Problem:** a check running while an order was approved could add a line the supplier's email never had; the product then looked
  "on order" forever.
- **Root cause:** the check read the draft without locking it.
- **Fix:** `services/checker.py` selects the draft `FOR UPDATE`, so an approve in flight finishes first. A test that could have left a
  checker thread running on PostgreSQL now always uses SQLite.
- **Regression risk:** low; the check may wait a moment for an approve. The PostgreSQL-only tests have not been run yet.

#### A second approve could still see the order as a draft (2026-12-12)
- **Problem:** after the first approve sent the email, a second one could see the status `draft` and send again.
- **Root cause:** the order lock returned an order already loaded in the session without refreshing it.
- **Fix:** `services/orders.py` adds `populate_existing` to the locking select.
- **Regression risk:** low; the order is re-read on every action.

#### Uploads had no request-size limit (2026-12-12)
- **Problem:** the 1 MB check ran only after the whole request body was accepted.
- **Root cause:** `MAX_CONTENT_LENGTH` was not set.
- **Fix:** `restock/__init__.py` sets `MAX_CONTENT_LENGTH`, and the 413 handler in `blueprints/stock/routes.py` shows the import page with a message.
- **Regression risk:** low; only requests over about 1.1 MB are refused.

#### CI never ran the restock tests; the integration test could not start (2026-12-12)
- **Problem:** `tests/unit.sh`, `tests/integration.sh` and `app/entrypoint.sh` were committed as mode 100644. CI's
  `scripts/unit-test.sh` checks `[ -x unit.sh ]` and fell back to unittest discovery, so the real tests never ran;
  `scripts/integration-test.sh` failed outright.
- **Root cause:** the repository has `core.filemode=false` on Windows, so the executable bit was never recorded.
- **Fix:** `git update-index --chmod=+x` on the three files; `tests/test_executable_bits.py` checks `git ls-files -s`
  shows 100755 for each.
- **Regression risk:** low; a new script added from Windows still needs the same command (the test only covers these three).

#### A new product was inactive and then vanished (2026-12-12)
- **Problem:** the new-product form had **Active** unticked, and the stock page listed only active products, so a
  new product disappeared with no way back except typing its edit URL.
- **Root cause:** `BooleanField("Active")` had no default; the stock page filtered on `active`.
- **Fix:** `blueprints/stock/forms.py` defaults **Active** to ticked for a new product (edit keeps the stored value);
  `blueprints/stock/routes.py` and `templates/stock/index.html` list inactive products last, greyed out, with an
  Inactive badge and an Edit link, no status and no days left.
- **Regression risk:** low; the stock page shows more rows. The check still only orders active products.

#### Concurrent stock writes could lose updates (2026-12-12)
- **Problem:** two **Simulate** clicks on two pods, or **Mark received** during a simulated day, read the same stock,
  and the later commit overwrote the earlier one; the ledger's `stock_after` no longer matched the stock.
- **Root cause:** `apply_change` computed from the stock already loaded in the session; only `/stock/change` locked
  the row, and it did not re-read a product already in the session.
- **Fix:** `services/stock.py` `lock_products(ids)` selects the products `FOR NO KEY UPDATE` in id order with
  `populate_existing`; `simulate_day`, `import_stock_csv` (after validation), `orders.mark_received` (after the order
  lock: order, then products) and `/stock/change` use it.
- **Regression risk:** medium; stock writes now wait for each other. SQLite ignores the lock (one worker). The
  PostgreSQL test `test_concurrent_stock_writes_add_up` has not been run yet (no local PostgreSQL).

#### Reset demo data could deadlock or fail a foreign key (2026-12-12)
- **Problem:** a reset running while an order was received or a day simulated could deadlock, or fail when a new
  movement pointed at a product being deleted, and the page showed a 500.
- **Root cause:** the reset's bulk deletes took row locks in a different order from the other actions, and a
  database error was not handled.
- **Fix:** `services/seed.py` locks every order row, then every product row, in id order (`FOR UPDATE`) before
  deleting, and clears the session with `expunge_all()` (SQLite reuses ids). `blueprints/demo/routes.py` turns a
  `DBAPIError` into a rollback and "Another change was in progress; try again."
- **Regression risk:** low; a reset may wait a moment for an action in flight.

#### A form posted after the session expired showed a bare 400 (2026-12-12)
- **Problem:** after the 8-hour session ended, any button gave "400 Bad Request: The CSRF session token is missing."
- **Root cause:** no handler for Flask-WTF's `CSRFError`.
- **Fix:** `security.py` handles `CSRFError`: signed out, it goes to `/login` with "Your session expired; please sign
  in again."; signed in, it goes back to the referring page on this site (through `safe_next`), or `/`, with "The
  form expired; please try again."
- **Regression risk:** low; a missing CSRF token on the login form now redirects to the login page instead of a 400.

#### Small fixes: PO year, check interval, session after reset (2026-12-12)
- **Problem:** an order drafted between 00:00 and 08:00 on 1 January (Singapore) got the previous year's number;
  `CHECK_INTERVAL_SECONDS=0` or less ran the check in a tight loop.
- **Root cause:** the PO number used the UTC year; the interval had no lower bound.
- **Fix:** `models/orders.py` takes the year in `Asia/Singapore` (`config.DISPLAY_TIMEZONE`, naive values read as
  UTC); `config.py` raises an interval below 10 s to 10 s with a warning. (The reset's `expunge_all()` is above.)
- **Regression risk:** low.

### linux-quiz

#### UAT smoke test failed with 502 just after an update (2026-12-07)
- **Problem:** the deploy rolled out, then the smoke test got `502 Bad Gateway` from `/healthz` (and a non-200 from `/` in an
  earlier run). Re-running the job passed.
- **Root cause (likely, from the logs and how shutdown works; not reproduced on the cluster):** gunicorn stops accepting
  connections as soon as it gets SIGTERM, while Traefik removes the terminating pod a moment later, so requests in that gap fail.
  Real users could hit the same gap on every update.
- **Fix:** `preStop: sleep 10` on the app container in `k8s/30-app-deployment.yaml`, checked by `tests/test_manifests.py`.
- **Regression risk:** low; each old pod takes about 10 s longer to stop. Other apps (including `apps/template`) have no such pause.

#### Next question repeated after about five questions (2026-12-06)
- **Problem:** on Render (database on Neon) the same question came back after about five questions.
- **Problem (clarified):** after skipping or escalating 5 questions, the next one could not be skipped or escalated: it came back every
  time, and only a correct answer moved on.
- **Root cause:** `recommendations.recommend_next` sorted by `(difficulty, already attempted, slug)`. Once the easy questions of the
  weakest category were all attempted, the first failed or skipped one won every time, so "Next question" served it again; a correct
  answer was the only way to drop it from the unsolved list. Nothing to do with Render or Neon.
- **Fix:** never-attempted questions first (weakest category that has one); when all are attempted, the one attempted longest ago.
  Added `test_recommend_does_not_repeat_while_unattempted_remain` and `test_recommend_rotates_retries_when_all_attempted`.
- **Regression risk:** low; only the order of the suggested question changes. Both new tests fail on the old code and pass now; the full suite passes except two `entrypoint.sh` tests that need `sh` and cannot run on Windows.

#### Hosted without an init step, the app returned 500 on an empty database (2026-12-06)

- **Problem:** the first deploy to a free Render web service with a new Neon database was live but every page returned 500:
  `psycopg.errors.UndefinedTable: relation "categories" does not exist`.
- **Root cause:** only the Kubernetes Deployment runs `flask --app wsgi ltq prepare` (as an initContainer). The image's `entrypoint.sh` just
  started gunicorn, so nothing created the tables or loaded the questions. Render's Docker Command field runs without a shell, so
  `prepare && entrypoint.sh` could not be chained there.
- **Fix:** `entrypoint.sh` runs `prepare` first when `RUN_PREPARE=1` and `DATABASE_URL` are set; test added in `test_app_factory.py`.
- **Regression risk:** low; off unless `RUN_PREPARE=1`, so the cluster and CI paths are unchanged.

The first entry is from its first UAT deploy; the rest were found before it was deployed, during its content batches and
its final review.

#### The first UAT deploy failed its smoke test on `/questions` (`curl: (23) Failure writing output`)

- **Problem:** the first linux-quiz deploy to UAT (2026-12-05, run 47494103701) rolled out fine, but its smoke test
  failed with `curl: (23) Failure writing output to destination` and `FAIL: /questions does not list
  memory-slow-website`. PRD was skipped.
- **Root cause:** `tests/integration.sh` piped `curl` into `grep -q` under `set -o pipefail`. `grep -q` exits at the
  first match; the question bank page (100 questions) is larger than one 16 KB write, so curl's next write fails
  (exit 23) and pipefail fails the check although the link was found. It passed against the pre-deploy container by
  timing luck. Reproduced locally 5/5 with a 400 KB page served by `python -m http.server`.
- **Fix:** read the page into a variable, then match with `[[ ... == *...* ]]` (as the `/healthz` check does).
  Checked against the same local page: passes 3/3 and still fails when the link is missing.
- **Regression risk:** low. Test script only; the app is unchanged.

#### The session cookie was not `Secure` when `COOKIE_SECURE` was on

- **Problem:** with `COOKIE_SECURE=true`, the guest cookie `ltq_id` was marked `Secure` but Flask's session cookie,
  which holds the CSRF token, was not, so a browser could send it over plain HTTP.
- **Root cause:** `COOKIE_SECURE` was only read by the identity code; `SESSION_COOKIE_SECURE` stayed at Flask's
  default (false).
- **Fix:** `SESSION_COOKIE_SECURE` follows `COOKIE_SECURE`. Test: `test_session_cookie_follows_cookie_secure`.
- **Regression risk:** low. Only affects deployments that set `COOKIE_SECURE=true`, which serve over HTTPS.

#### A pasted answer with invisible zero-width characters was marked wrong

- **Problem:** `free -h` copied from some chat apps or web pages carries a zero-width space or byte-order mark, so
  a correct answer did not match.
- **Root cause:** the matcher removed control characters but not U+200B-U+200D, U+2060 or U+FEFF.
- **Fix:** those characters are removed with the control characters. Test: `test_zero_width_characters_are_removed`.
- **Regression risk:** none; no command contains them.

#### Editing a question that someone has solved would make every later deploy fail

- **Problem:** after a learner solved a question, any edit to that question's file (even its title) made
  `flask ltq prepare` fail on PostgreSQL with a foreign-key error, so the initContainer would crash-loop and no
  deploy could succeed until the database was repaired by hand.
- **Root cause:** the content sync replaced all of an edited question's accepted answers, deleting rows that
  `submissions.matched_answer_id` still pointed at. The tests used SQLite, which ignores foreign keys by default.
- **Fix:** the sync keeps the row of every answer that is still accepted; the key is `ON DELETE SET NULL` for
  answers that are removed; SQLite now enforces foreign keys, so the tests behave like PostgreSQL. Test:
  `tests/test_content_resync.py`.
- **Regression risk:** low. The change is in migration `0001`, which has never run against a real database; a
  local Compose database from before needs `docker compose down -v`.

#### A worker's first page or answer returned 500 when `SECRET_KEY` is not set

- **Problem:** with the key stored in the database (the Kubernetes default), the first question page or POST that
  each fresh gunicorn worker served after a deploy or restart failed with 500.
- **Root cause:** the stored key was loaded in a `before_request` hook, but Flask opens the session before those
  hooks run, so the session and CSRF had no key on that first request. The test warmed the worker with
  `/healthz` first, which hid it.
- **Fix:** the session interface loads the key before opening the session. Health probes and static files open no
  session, so they no longer touch the database. Tests: `tests/test_secret_key.py`.
- **Regression risk:** low. Integration test passes against the production config with no key and no database.

#### Two answers sent at the same moment counted an attempt twice

- **Problem:** a double click or two tabs could both finish the same attempt: the answer streak went up by 2, a
  second correct submission was stored and the result showed "+0 XP". Reveal racing a correct answer let the last
  request decide the status.
- **Root cause:** `finish()` checked the attempt's status in Python and locked only the stats row.
- **Fix:** `finish()` claims the attempt with `UPDATE … WHERE status = 'open'`; the request that loses rolls back
  and returns the stored result. The stats row is re-read under its lock. Test:
  `test_concurrent_close_is_counted_once`.
- **Regression risk:** low. One extra UPDATE per finished attempt.

#### `sudo -l` was graded as `-l`

- **Problem:** the answer matcher strips a leading `sudo ` from typed answers, so `sudo -l` became `-l` and the
  question about it had to accept a bare `-l`.
- **Root cause:** the prefix rule did not tell `sudo` before a command from `sudo` with its own options.
- **Fix:** `sudo` is kept when the next word is an option (`sudo -l`, `sudo -u user cmd`). Test:
  `test_sudo_followed_by_its_own_option_is_kept`.
- **Regression risk:** low. An answer like `sudo -u postgres psql` must be listed in full where a question wants it.

#### The PR's lint job failed on `integration.sh`

- **Problem:** the first CI run of the linux-quiz PR failed `lint` (and so `quality`): shellcheck SC2015 in
  `apps/linux-quiz/tests/integration.sh`.
- **Root cause:** the CSRF/attempt check used `[ … ] && [ … ] || fail …`, which shellcheck flags because `fail`
  could also run when the tests pass. shellcheck is not installed on the machine the app was built on, so CI was
  its first run.
- **Fix:** an explicit `if [ -z … ] || [ -z … ]; then fail …; fi`.
- **Regression risk:** none; same behaviour. Integration test passes against the production config.

#### Some accepted answers were shown in a case that does not work

- **Problem:** the answers shown to learners included `getconf _nprocessors_onln`, `find … -size +1g` and
  `pkill -f 'q reports'`, which fail or match nothing on a real host.
- **Root cause:** an exact answer is also the text shown under "also accepted", and the README told authors to
  write answers in lower case. Matching ignores case either way.
- **Fix:** those answers use their real case, and the README now says to write shown answers as typed.
- **Regression risk:** none; grading is unchanged.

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


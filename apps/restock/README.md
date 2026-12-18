# Restock (RestockR)

Automatic stock replenishment for a café. On screen it is called **RestockR**; the folder, image, namespaces,
hostname and CLI stay `restock`. A background check finds products that are running low and drafts one
purchase order per supplier. The manager reviews each draft, approves it, and the app emails it to the supplier.
When the goods arrive, one click puts the stock back. Every step is written to an audit log.

This is a case study, not a product. It is built to be shown: one business problem solved end to end, and the
DevOps behind it (a pipeline with a PRD approval, and a database that survives a worker being switched off).
Built with Flask, PostgreSQL (CloudNativePG), Mailpit and Bootstrap 5.

Design: [docs/superpowers/specs/2026-12-12-restock-design.md](../../docs/superpowers/specs/2026-12-12-restock-design.md).
Look and in-app guide: [docs/superpowers/specs/2026-12-18-restock-redesign-design.md](../../docs/superpowers/specs/2026-12-18-restock-redesign-design.md).
Spending and waste: [docs/superpowers/specs/2026-12-19-restock-spending-waste-design.md](../../docs/superpowers/specs/2026-12-19-restock-spending-waste-design.md).

**Status:** deploys are switched on (see [Turning it on](#turning-it-on)): merging to `main` deploys UAT, then PRD
after approval. The [UAT acceptance steps](#uat-acceptance-steps) have not been run yet.

## The problem

A café keeps running out of things. Reordering is manual: the manager exports an inventory report, reads it, spots
what is low and emails each supplier by hand. So items run out, orders go twice or not at all, and nobody can say
later who ordered what.

| | Before | With Restock |
|---|---|---|
| Finding what is low | Read an exported report | A check runs by itself (every 60 s in UAT, 15 min in PRD) or on a button |
| Writing the order | Type an email per supplier | One draft per supplier, filled in with the reorder quantities |
| Double orders | Easy to miss that something is already ordered | A product on an open order is skipped by the next check |
| Sending | Copy, paste, send | **Approve and send**: the app renders and sends the email once |
| Receiving | Update a spreadsheet, maybe | **Mark received**: stock goes up, with a record of why |
| Who ordered what | Nobody knows | The audit log: who, what, when |
| What it costs | Add up invoices | **Spending**: by day, week and month, supplier and product, with what was thrown away |

The sender and every supplier address use the reserved `.example` domain, and mail goes only to Mailpit (a test
inbox), in UAT and in PRD. Real email is out of scope: the platform has no way to hand the app an outside password
yet.

## Architecture

```
            restock.192.168.0.120.nip.io
                     │ Traefik Ingress
          ┌──────────┴───────────┐
       "/"│                      │"/mailpit"
   ┌──────▼───────┐       ┌──────▼────────┐
   │ restock (×2) │──SMTP─▶ restock-mailpit│  test inbox, 1 pod
   │ Flask, timer │ :1025 │ web UI :8025   │
   └──────┬───────┘       └───────────────┘
          │ restock-pg-rw:5432
   ┌──────▼──────────────────────┐
   │ restock-pg: PostgreSQL ×2   │  CloudNativePG, one copy per worker
   └─────────────────────────────┘
```

UAT is `http://restock.192.168.0.120.nip.io/` and PRD is `http://restock.192.168.0.121.nip.io/`.

- **App:** 2 pods spread across the workers. Each pod runs 2 gunicorn workers. An init container runs
  `flask --app wsgi restock prepare`: it migrates the database and loads the demo shop (only when there are no
  products), under a Postgres advisory lock, so two pods can start at once.
- **Database:** `restock-pg`, a CloudNativePG `Cluster` with two instances on different workers, 1 Gi each, with
  synchronous replication. Same design as `linux-quiz`: see `docs/agent-rules/apps-with-db-ha-rules.md`.
- **Mailpit:** one replica, on purpose. Its inbox lives inside the pod, so two replicas would split the mail
  between two inboxes. The emails are throwaway. If Mailpit is down, sending fails, the order shows
  **Send failed** with a **Retry** button, and nothing is lost. It has no login (home network, fake data) and no
  relay, so it cannot pass mail on. Its web page is served at `/mailpit/` on the app's own host.
- **Locked down:** the pods run non-root, with a read-only root filesystem, all capabilities dropped and no
  service-account token.

Decisions worth knowing:

- **Money and time:** prices are in SGD (shown as `S$1,234.50`, stored as `Numeric(10, 2)`). Times are stored in
  UTC and shown in Singapore time (`12 Dec 2026, 14:05`).
- **Stock only changes through the ledger.** Every change (sale, adjustment, waste, CSV import, receiving a delivery)
  writes a stock movement with the stock after it. The product edit page shows stock read-only; a new product
  books its starting stock as an "Opening stock" adjustment.
- **Past figures never move.** Spend uses the price on the order line, and a waste entry stores the unit cost it had
  that day, so changing a product's price later changes only the stock value.
- **The check is a background thread, not a CronJob.** The deployer may not create CronJobs, so each gunicorn
  worker starts a timer thread (`RUN_CHECKER=true`) and the threads share the work through the database (below).

## The pages

All pages need the manager login, except `/login`, `/healthz`, `/readyz` and static files. Anything else
redirects to the login page. Signed in, every page has a sidebar (the Orders link shows how many drafts wait) and a
**?** button that opens the guide. All styling is in `static/css/app.css`: the Content-Security-Policy blocks inline
styles and scripts, and a test fails if a template uses one. Fonts (Inter, Space Grotesk) are served from the app too,
like Bootstrap: see `static/vendor/SOURCES.md`.

| Page | What it does |
|---|---|
| **Stock** (`/`) | Five tiles (active products, low stock, waiting approval with the S$ total, on the way, spent this month), a banner naming each draft's supplier and total, filter buttons All / Low / Ordered / OK (`?show=low`), and every product with stock, reorder point, days left (with a bar), supplier and status. Sorted by days left, soonest first; inactive products last, greyed out with an Inactive label and an Edit link; they are never Low. Buttons: **Run check now**, **Simulate a day of sales**, **Record stock change**, **Import stock count** |
| **Product** (`/products/new`, `/products/<id>/edit`) | All product fields. Stock is read-only when editing |
| **Record stock change** (`/stock/change`) | A sale (-n), an adjustment (+/-n with a note) or waste (-n with a reason: expired, damaged, spilled or made wrong, other) |
| **Import stock count** (`/stock/import`) | Upload a CSV `sku,stock` (header required, up to 1 MB and 1000 rows). Every row is checked first; one bad row or unknown SKU rejects the whole file and lists the problems. An Excel CSV (BOM, `\r\n`) works |
| **Suppliers** (`/suppliers`) | List, add, edit: name, email, lead time |
| **Orders** (`/orders`) | Tabs: Waiting approval, Sent (with Send failed), Received, Rejected |
| **Order** (`/orders/<id>`) | Lines with quantity and cost. Draft: edit quantities (0 removes a line), **Approve and send**, **Reject** with a reason. Sent: the email as sent, **Mark received**. Send failed: the error and **Retry** |
| **Spending** (`/spending`) | Six tiles (today, this week, this month, still to arrive, wasted this month, stock value), then a chart, suppliers (with deliveries on time), top products and waste for **This week**, **This month** or **3 months** (`?period=week`). Spend is what received orders cost, on the Singapore day they arrived. "vs last week" and "vs last month" compare the same number of days. Waste is never taken off the spend |
| **Audit log** (`/audit`) | The latest 200 entries, newest first |
| **Demo tools** (`/demo`) | **Reset demo data** (needs a confirm box). It keeps the audit log and adds a `demo.reset` entry |
| **How to use RestockR** (`/help`) | The guide: the ordering cycle, a two-minute walkthrough, the words, the order statuses, everyday tasks, common questions |
| `/healthz`, `/readyz` | Alive without the database; ready only when `SELECT 1` works |

The demo shop is a café with 30 products (coffee beans, tea, milk, syrups, bread, pastries, cups, lids, packaging) and
4 suppliers. A few products start near their reorder point. **Simulate a day of sales** sells each active product
about its typical daily amount (randomly 0.5 to 1.5 times), never below zero, and pushes a few more to Low.

**Sample history.** The demo shop comes with 13 weeks of received orders and waste, ending the day before it was
loaded, so Today starts at S$0.00. It is loaded only into an empty shop or by **Reset demo data**: a shop that was
running before this feature keeps its data and shows an almost empty Spending page until you press
**Reset demo data** once. Press it before a demo too, when the last reset was days ago.

Order status: `draft` -> (approve) -> `sent` or `send_failed` -> (retry) -> `sent` -> (mark received) ->
`received`. A draft can also be `rejected`. An order is **open** while it is `draft`, `sent` or `send_failed`.

## How the check runs once across pods

The Deployment has 2 pods with 2 workers each, so 4 timer threads wake up every `CHECK_INTERVAL_SECONDS`. Only one
of them should do the work.

1. A thread opens a transaction and asks Postgres for `pg_try_advisory_xact_lock(7340002)`. If another thread
   has it, this one skips.
2. With the lock, it skips again if the last check ran less than 0.9 x the interval ago (the time is stored in
   the database, `app_settings.last_check_at`).
3. Otherwise it runs the check in that same transaction and the lock is released on commit.

**Run check now** takes the same lock but waits up to 5 s for it and ignores the last-check time. On SQLite (the CI
container test, one worker) there is no lock and no thread. The thread starts only in gunicorn workers, never in
the init container or in tests.

The check itself: a product is low when it is active and `stock <= reorder point`. A low product that is already on
an open order is skipped (this is what stops duplicates). The rest are grouped by supplier; the check adds lines to
that supplier's draft if there is one, or creates a new draft. It then writes the time, a one-line summary and an
audit entry.

**Approving sends one email.** Every order action (approve, retry, reject, receive, edit quantities) first locks
the order row with `SELECT ... FOR UPDATE` and re-reads it. A second click, or a stale second browser tab, finds
the order already moved on, changes nothing, and shows its current state with a message. **Retry** renders the
email again for the supplier's current address. One window remains: if the email is sent but the commit after it
fails (say the primary dies at that instant), the order stays a draft and a second **Approve** sends it again. That
is the at-least-once trade-off, chosen over an order stuck as "sending" with nobody knowing whether it went out.

**Stock writes add up.** Every stock change (sale, adjustment, import, simulated day, delivery) first locks the
products' rows (`SELECT ... FOR NO KEY UPDATE`, in id order) and re-reads their stock, so two pods never lose an
update and the ledger's "stock after" always matches the stock. **Reset demo data** locks every order and product
row first, so it waits for actions in flight; if it still collides with one, it says so and deletes nothing.

## How a change is deployed

Same pipeline as `linux-quiz`; this repository has no Ansible and never touches the cluster setup.

1. A pull request runs `pr-checks.yml`: lint and validate, the unit tests, a build, the integration test against the
   container and an image scan.
2. On merge to `main`, the `apps` workflow tests, scans and builds the image `ghcr.io/zulhardy-lab/restock`, runs
   `tests/integration.sh` against the bare image (no database, no password), then deploys **UAT** and smoke-tests
   it through the Ingress.
3. **PRD** waits for the GitHub `prd` environment approval from a reviewer, then deploys the same image.

Onboarding (namespaces `restock-uat` and `restock-prd`, the deploy accounts) is done by the same workflow. Adding
the app needed no change in `private-homelab`.

**Going back to an older version.** The migration `0002_waste` adds waste to the stock ledger, and an image from
before it does not start on the new database. Undo the migration first, with the newer image still running:
`flask --app wsgi db downgrade 0001_initial` in an app pod. Waste entries become adjustments with the reason in the
note; what they cost is lost. Then deploy the older image straight away: until it runs, recording a stock change,
receiving an order and the Spending page all fail, and a pod of the newer image that restarts migrates the database
again (then repeat the downgrade).

## What happens when a worker dies

- **A worker without the database primary:** the app pods on it are rescheduled or the other pod keeps serving.
  Nothing changes for the manager.
- **The worker with the primary:** CloudNativePG promotes the other instance and moves `restock-pg-rw` to it.
  The app reconnects on its next request. Orders and stock are not lost, because the standby has every committed
  change (synchronous replication).
- About 10 minutes later a new database copy comes up on the third worker, and the Cluster is back to two instances.

**There are no backups.** Both copies are on the cluster's own disks, and the platform has no backup yet. If the
whole cluster is lost, the data is lost. That is acceptable here because the data is demo data, and
**Reset demo data** rebuilds it.

## Read the manager password

The login is the user name `manager` and a random password in the Secret `restock-manager`, created on the first
deploy from `generated-secrets`. It is never in Git, logs or a page. On master01:

```bash
kubectl -n restock-uat get secret restock-manager -o jsonpath='{.data.password}' | base64 -d
kubectl -n restock-prd get secret restock-manager -o jsonpath='{.data.password}' | base64 -d
```

The login allows 5 attempts a minute per address **per gunicorn worker** (the limiter keeps its counts in each
worker's memory; there is no shared store), so with 2 pods of 2 workers an address gets up to 20 a minute. The
session lasts 8 hours; a form posted after it expired goes to the login page with a message instead of an error.

## The 2-minute demo

Open the app and log in as `manager`. The same walkthrough is in the app: **How to use RestockR** in the sidebar.

1. **Stock** (`/`): the shop, with a few products near their reorder point. Point at the days-left column.
2. Press **Simulate a day of sales**. A few more products turn Low.
3. Press **Run check now**. The banner says N orders are waiting for approval, one per supplier. (In UAT the timer
   would also do it within a minute, but a demo should not wait.)
4. Open **Orders**, open a draft, change a quantity, then press **Approve and send**. The order is `sent` and the
   page shows the email as it was sent.
5. Open `/mailpit/` on the same host. The email is in the inbox, addressed to a `.example` supplier.
6. Back on the order, press **Mark received**. Go to **Stock**: the stock is up and the products are OK again.
7. Open **Spending**: Today shows what that delivery cost. Press **3 months** for the sample spend by supplier and
   product, and what was thrown away.
8. Open **Audit log**: every step above, with who and when. Everything you pressed, including the draft from
   **Run check now**, is recorded as `manager`; a check run by the background timer is recorded as `system`.
9. Optional, for the DevOps story: switch off the worker that holds the database primary (see the next section),
   then approve another order within a minute. It still works.

If you stop before the end, or change a lot, **Demo -> Reset demo data** puts the shop back.

## UAT acceptance steps

Nothing here can be run from the repository: the owner runs these in UAT and checks the output. They are the steps
of `docs/agent-rules/apps-with-db-ha-rules.md` (section 6), plus the app flow.

1. `kubectl -n restock-uat get cluster,pods -o wide`: the Cluster is healthy with 2 instances on different workers,
   and the 2 app pods are spread across the workers.
2. Press **Reset demo data** once, then run the 2-minute demo above, up to step 8.
3. Shut down the worker that holds the database **primary**. Within about a minute
   `http://restock.192.168.0.120.nip.io/` answers again and the Cluster shows the other instance as primary. Log in
   and approve an order: it works, and the email reaches Mailpit (if the worker you shut down was running Mailpit,
   it restarts on another worker with an empty inbox, which is fine).
4. About 10 minutes after the worker went down, a new database copy is Running on the third worker, with a new
   PVC, and the Cluster is back to 2 ready instances. Do not go by its name: it can come back under the lost
   copy's name.
5. Start the worker again. Everything stays healthy and the old pods leave `Terminating`.

If step 4 does not happen, look at `kubectl -n cnpg-system get cronjob,jobs,pods -o wide` and the latest job's log
(`private-homelab` `docs/POSTGRES.md`, "Rebuilding a lost copy").

## Run it locally

With Docker Compose (PostgreSQL, Mailpit and the app on <http://localhost:8080>):

```bash
cd apps/restock
cp env.example .env          # then change the passwords; .env is git-ignored
docker compose up -d --build
```

Log in as `manager` with the `MANAGER_PASSWORD` from `.env`. Sent emails show in Mailpit on
<http://localhost:8025>. The stock check runs every 30 s. Data lives in the named volume `pgdata` and survives
`docker compose down`; `docker compose down -v` deletes it.

Without a database (in-memory SQLite, one worker, demo shop loaded, everything lost when it stops; login always
fails because there is no `MANAGER_PASSWORD`, unless you set one):

```bash
cd apps/restock/app
pip install -r requirements.txt
MANAGER_PASSWORD=local-only flask --app wsgi run --port 8080
```

## Test it

```bash
bash apps/restock/tests/unit.sh                                   # unit tests and manifest checks (SQLite)
bash apps/restock/tests/integration.sh http://localhost:8080      # against a running instance
```

`integration.sh` checks `/healthz`, `/readyz`, that `/` redirects to the login page, that the login form has a
CSRF token and that a login posted without one is sent back to the login page. It never logs in, because the
pipeline cannot read the password. CI runs it against the bare image before deploying, and through the Ingress
after.

With `TEST_DATABASE_URL` set, `unit.sh` runs the whole suite on PostgreSQL instead of SQLite, including the two tests
marked `postgres`, which are skipped otherwise: two checks at once run only once, and two simulated days plus a delivery
at the same moment leave a ledger that adds up to the stock. CI does not set it, so run it by hand when the database or
the locking changes. Last run: 2026-12-19 on PostgreSQL 17.12, 315 passed, 0 skipped. To run it:

```bash
TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost:5432/restock_test bash apps/restock/tests/unit.sh
```

The tests drop and recreate every table, so use an empty throwaway database, never the app's. For example, against
the compose `db` service: publish its port for the run (add
`ports: ["127.0.0.1:55432:5432"]` under `db`) and create a separate database with
`docker compose exec db createdb -U restock restock_test`. These tests do not cover the cluster: see the
[UAT acceptance steps](#uat-acceptance-steps).

## Configuration

| Variable | Default | Notes |
|---|---|---|
| `DATABASE_URL` | unset: in-memory SQLite, one worker | `postgresql+psycopg://...` |
| `REQUIRE_DATABASE` | `false` | `true` in Kubernetes and Compose: refuse to start without `DATABASE_URL` or without `MANAGER_PASSWORD` |
| `MANAGER_PASSWORD` | unset: login always fails | In Kubernetes from the Secret `restock-manager` |
| `SECRET_KEY` | unset: generated once and stored in the database, shared by every pod | |
| `SMTP_HOST` / `SMTP_PORT` | `localhost` / `1025` | Kubernetes: `restock-mailpit` / `1025`. No login, no TLS, 5 s timeout |
| `RUN_CHECKER` | `false` | `true` in the Deployment and Compose: start the timer thread in each gunicorn worker |
| `RESTOCK_ENV` | unset | `uat` or `prd`; sets the check interval |
| `CHECK_INTERVAL_SECONDS` | `60` (`900` when `RESTOCK_ENV=prd`) | Overrides the above |
| `RESTOCK_CONFIG` | `production` | `development`, `testing` or `production` |
| `COOKIE_SECURE` | `false` | `true` once served over HTTPS |
| `TRUST_CLOUDFLARE` | `false` | `true` behind Cloudflare: rate limits use `CF-Connecting-IP` |
| `LOG_LEVEL` | `INFO` | |

Fixed in code, not configurable: currency `S$`, display time zone `Asia/Singapore`, uploads capped at 1 MB (a larger
request gets a 413 page). With a database the app starts 2 gunicorn workers; without one, 1.

## Turning it on

Deploys were switched on by deleting `apps/restock/deploy.disabled`, after the memory check below. To stop them
again, see [docs/STOP-AN-APP.md](../../docs/STOP-AN-APP.md). The workers have 2 GB each, so before enabling it the
owner checks how much memory is already reserved:

```bash
kubectl top nodes
kubectl describe nodes k8s01 k8s02 k8s03 | grep -A8 "Allocated resources"
```

What Restock asks for (from `k8s/`): the database 2 x 128Mi, the app 2 x 128Mi, Mailpit 32Mi, so about **544Mi
requested** in total. The limits add up to about 1.6 Gi (database 2 x 512Mi, app 2 x 256Mi, Mailpit 128Mi), which is
what it can use at most. If requests on a worker would pass about 75% of its memory after losing one worker, do not
enable it. To enable it, delete `apps/restock/deploy.disabled` in a pull request.

Checked on 2026-12-18: each worker has about 1.9 GiB allocatable, with 548, 384 and 176 Mi already requested on
k8s01, k8s02 and k8s03. With Restock's 544Mi added and any one worker down, the other two stay well under 75%.

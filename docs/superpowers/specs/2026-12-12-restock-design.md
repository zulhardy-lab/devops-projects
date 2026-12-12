# Design: Restock, automatic stock replenishment (`apps/restock/`)

Date: 2026-12-12. Status: **approved** (2026-12-12). Size: project.

## 1. Intent

A small web app for a shop that runs out of stock because reordering is manual. Today the manager exports an
inventory report, reads it, spots what is low and emails each supplier by hand, so items run out, orders go twice
or not at all, and nobody can say later who ordered what.

Restock does the reading and the drafting. A background check finds products at or below their reorder point and
drafts **one purchase order per supplier**. The manager reviews each draft, approves it, and the app emails it to
the supplier. When the goods arrive, the manager marks the order received and the stock goes back up. Every step is
in an audit log.

**Who it is for: interviewers**, shown by the owner (screen share, in person, or a recorded video). Nobody else
uses it. In a few minutes it must show a real business problem being solved **and** the DevOps behind it: the
pipeline, the PRD approval, and a database that survives a worker being switched off.

**Why this app:** it is the "a person copies data from system A to system B" kind of problem, it reuses what the
homelab already has (CloudNativePG, the pipeline, floating IPs), and its few new pieces (a scheduled check that runs
once across pods, an approval step, outgoing email) are good talking points.

### Goals (v1)

- Products, suppliers and stock levels kept in PostgreSQL, edited through web pages.
- A stock check that runs by itself on a timer, plus a **Run check now** button.
- Draft purchase orders, one per supplier; the manager edits quantities, then approves or rejects.
- Approving emails the order to the supplier (to Mailpit, a test inbox); the sent email is also shown in the app.
- **Mark received** adds the stock back.
- An audit log of every change: who, what, when.
- Demo tools: a seeded shop, **Simulate a day of sales**, **Reset demo data**.
- A CSV upload of a stock count (the "inventory export" of the story).
- A README written as a case study, with a 2-minute demo script.
- Runs as 2 pods with a 2-copy database; survives one worker being switched off.

### Non-goals (v1)

- More than one user, or roles (one manager account only).
- A public link (Cloudflare Tunnel). The owner shows the app; it stays on the home network.
- Real email. Mail goes to Mailpit only, in UAT **and** PRD. Real email needs a way to give the app an outside
  password, which the platform does not have yet.
- Partial deliveries, supplier replies, a supplier portal, PDF purchase orders, several shops or currencies.
- A Kubernetes CronJob, ArgoCD, Prometheus metrics or alerts.
- Backups (the platform has none yet; the README says so).

### Anti-goals (it fails even if it "works")

- An order emailed twice (double click, two pods, a retry after success).
- Two open orders for the same product.
- Stock going below zero.
- An email reaching a real mailbox.
- A demo that needs waiting: every step must be triggerable on the spot.
- The manager password in Git, in logs, or on a page.
- Orders or stock lost when a worker is switched off.

## 2. Constraints

All from this repository's rules (`README.md` "Rules for your Kubernetes files", `docs/agent-rules/`) and the
platform (`private-homelab`):

- Object kinds: Deployment, StatefulSet, Service, ConfigMap, PersistentVolumeClaim, Ingress,
  HorizontalPodAutoscaler, Job, Secret (create only), CloudNativePG Cluster. **No CronJob.**
- At least 2 replicas spread over the workers, unless the app cannot (then 1, with the reason written down).
- Secrets: only the operator's `<app>-pg-app`, and random values from `apps/<app>/generated-secrets`.
- Database: follow `docs/agent-rules/apps-with-db-ha-rules.md` exactly (copy linux-quiz's Cluster and wiring).
- Workers have 2 GB each. Before the first deploy, the owner shares `kubectl top nodes` and
  `kubectl describe nodes | grep -A8 "Allocated resources"`. If memory requests would pass about 75% of a worker
  after losing one, stop and say so. Until then the app carries `deploy.disabled`.
- The CI container test runs the image **without a database** (in-memory SQLite, one worker) and without Mailpit.
  The app must start and serve its public pages there.
- Addresses: UAT `http://restock.192.168.0.120.nip.io/`, PRD `http://restock.192.168.0.121.nip.io/`.
- Prices in **SGD** (shown as `S$`) and times in **Singapore time** (`Asia/Singapore`; stored as UTC). Decided by
  the owner (2026-12-12).

## 3. Approaches

| | Approach | Trade-off |
|---|---|---|
| **Picked** | **Like linux-quiz:** plain `k8s/` files, deployed by the `apps` workflow; UAT on merge, PRD after the GitHub `prd` approval | Every piece is proven. The manager password can be a generated Secret. Story: "the pipeline tests, scans, deploys and waits for my approval" |
| Considered | Helm chart deployed by ArgoCD, like dreadnought | Stronger GitOps story, and ArgoCD's `apps` project does allow the Cluster kind. But it would be the first database app on ArgoCD (untested), it can't use generated Secrets (the login would need another design), and it needs a PR in `devops-projects-env`. dreadnought already tells the ArgoCD story; moving later is a documented procedure |
| Dropped | A Kubernetes CronJob for the check | Not allowed for apps; needs a `private-homelab` change and platform approval first |
| Dropped | A separate pod just for the check | Costs memory the workers don't have; the check is tiny |

The owner picked the first (2026-12-12).

## 4. How it works

### 4.1 Pieces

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

- **App:** Flask + Flask-SQLAlchemy + Flask-Migrate + Flask-WTF + Flask-Limiter + gunicorn, same versions and
  structure as linux-quiz (`app/`, `wsgi.py`, `entrypoint.sh`, `migrations/`, a package `restock/` with
  blueprints, models, services, templates). Bootstrap 5 pages served by the app, no JavaScript framework.
- **Database:** `restock-pg`, database and owner `restock`, copied from linux-quiz's `10-db-cluster.yaml`.
- **Mailpit:** `docker.io/axllent/mailpit`, pinned by digest (look it up when building, write down the date).
  One replica: its inbox lives in the pod, so two replicas would split mail between two inboxes. If it is down,
  sending fails and the order shows **Send failed, Retry** (section 4.5); nothing is lost. Web UI under
  `/mailpit` on the app's own host (`MP_WEBROOT=mailpit`), no login (home network, fake data). No relay
  configured, so it cannot pass mail on.

### 4.2 Data (PostgreSQL, Alembic migrations)

| Table | Columns (main ones) |
|---|---|
| `suppliers` | id, name (unique), email, lead_time_days |
| `products` | id, sku (unique), name, unit ("bag 1 kg"), stock (≥ 0), reorder_point (≥ 0), reorder_qty (> 0), unit_cost (numeric 10,2), daily_sales (typical units per day, for the simulator and "days left"), supplier_id, active |
| `purchase_orders` | id, number (`PO-2026-0001`, unique, from a database sequence so two pods never pick the same one), supplier_id, status, created_by (`system` or `manager`), created_at, sent_at, received_at, rejected_at, reject_reason, email_text (the copy that was sent) |
| `po_lines` | id, po_id, product_id, quantity (> 0), unit_cost (copied at drafting); unique (po_id, product_id) |
| `stock_movements` | id, product_id, change (+/−), stock_after, reason (`sale`, `simulated_sale`, `adjustment`, `import`, `received`), note, actor, created_at |
| `audit_log` | id, at, actor (`manager` or `system`), action (`po.drafted`, `po.approved`, `po.sent`, `po.send_failed`, `po.rejected`, `po.received`, `product.*`, `supplier.*`, `stock.*`, `check.run`, `demo.*`, `login.ok`, `login.failed`), target (e.g. `PO-2026-0003`), details |
| `app_settings` | key, value: the session key (linux-quiz's `get_or_create_secret_key`), `last_check_at`, `last_check_summary` |

Order status: `draft` → (approve) → `sent` or `send_failed` → (retry) → `sent` → (mark received) → `received`.
`draft` → (reject) → `rejected`. **Open** means `draft`, `sent` or `send_failed`.

### 4.3 The stock check

1. **Low** means `active` and `stock <= reorder_point`.
2. Skip a low product that is already on an open order. This is what stops duplicates.
3. Group the rest by supplier. If that supplier already has a `draft`, add lines to it; otherwise create a new
   draft. Quantity is the product's `reorder_qty` (the manager can change it in the draft).
4. Write `last_check_at`, a one-line summary ("2 drafts, 5 products"), and an audit entry.

**Once across pods:** each gunicorn worker in each pod runs a background thread that wakes every
`CHECK_INTERVAL_SECONDS` (UAT `60`, PRD `900`). It opens a transaction, takes
`pg_try_advisory_xact_lock(<fixed key, different from the migration lock>)`; if it doesn't get it, it skips. With
the lock, it skips again if `last_check_at` is less than 90% of the interval ago; otherwise it runs the check in
that same transaction. **Run check now** takes the same lock (waiting up to 5 s) and ignores `last_check_at`.
On SQLite (CI container test, one worker) there is no lock and the thread is not started. The thread is started
only by gunicorn workers (`RUN_CHECKER=true` in the Deployment), never in the `prepare` init container or tests.

### 4.4 Pages (all need the manager login, except login and health)

| Page | What it does |
|---|---|
| **Stock** (`/`) | Every product: stock, reorder point, days left (stock ÷ daily_sales), supplier, status **OK / Low / Ordered**. Banner "N orders waiting for approval →". Last check time and summary. Buttons: **Run check now**, **Simulate a day of sales** |
| **Product** new/edit | All product fields; supplier from a list |
| **Suppliers** list, new/edit | Name, email, lead time |
| **Orders** | Tabs: Waiting approval, Sent (with Send failed), Received, Rejected |
| **Order** | Lines with SKU, name, quantity, cost, total; expected delivery (sent date + lead time). Draft: edit quantities (0 removes the line), **Approve and send** (disabled with no lines), **Reject** with a reason. Sent: the email as sent, **Mark received**. Send failed: the error, **Retry** |
| **Record stock change** | Pick a product: a sale (−n) or an adjustment (±n with a note) |
| **Import stock count** | Upload CSV `sku,stock` (header required, up to 1 MB / 1000 rows). All rows checked first; any bad row or unknown SKU rejects the whole file and lists the problems. Otherwise sets each stock and records an `import` movement with the difference |
| **Audit log** | Latest 200 entries, newest first |
| **Demo** | **Reset demo data** (with a confirm checkbox): takes the check's lock (so it never runs during a check), deletes orders, movements, products, suppliers, reseeds; the audit log is kept and gets a `demo.reset` entry |
| `/healthz`, `/readyz` | As linux-quiz: alive without the database; ready only when `SELECT 1` works |

**Simulate a day of sales:** for each active product, sell `round(daily_sales × random 0.5–1.5)`, never below 0,
recorded as `simulated_sale`. The seed data is chosen so one simulated day pushes 2–4 products to Low.

**Seed:** when `prepare` finds no products, it creates a café's supplies: about 30 products (coffee beans, milk,
cups, lids, syrups, pastries, packaging) and 4 suppliers, a few products already near their reorder
point. Supplier emails use the reserved `.example` domain (`orders@kopico.example`), so even a misconfigured
mail server could not deliver them. Sender: `Restock <orders@restock.example>`.

### 4.5 Sending an order

On **Approve and send**: lock the order row (`SELECT … FOR UPDATE`); if it isn't `draft` any more, do nothing and
show its current state (this stops double sends). Render the email (plain text and HTML: number, date, supplier,
lines, total, expected delivery), store it in `email_text`, send it over SMTP to `SMTP_HOST:SMTP_PORT`
(`restock-mailpit:1025`, no login, no TLS, 5 s timeout). Success → `sent`, `sent_at`. Failure → `send_failed`
with the error shown, audit entry `po.send_failed`; **Retry** does the same from `send_failed`.

### 4.6 Login and security

- One account, user name `manager`. The password comes from `MANAGER_PASSWORD`: in Kubernetes, the Secret
  `restock-manager` (key `password`) from `generated-secrets`, read once by the owner on master01 with
  `kubectl -n restock-uat get secret restock-manager -o jsonpath='{.data.password}' | base64 -d`.
- With `REQUIRE_DATABASE=true` and no `MANAGER_PASSWORD`, the app refuses to start. Without a database (CI) and no
  password, login always fails with "not configured"; public pages still work.
- Compared in constant time; 5 login attempts per minute per address per gunicorn worker (Flask-Limiter with in-memory
  storage; no shared store, so the real ceiling is that times the number of workers). Session cookie HttpOnly,
  SameSite=Lax, 8-hour lifetime. CSRF on every form (Flask-WTF). Security headers as linux-quiz.
- Pods: non-root, read-only file system, no ServiceAccount token, all capabilities dropped (as linux-quiz).

### 4.7 Kubernetes files (`apps/restock/k8s/`)

| File | Content |
|---|---|
| `10-db-cluster.yaml` | Copy of linux-quiz's, database and owner `restock`, storage 1Gi |
| `20-mailpit.yaml` | Deployment (1 replica, the reason in a comment) and Service `APP_NAME-mailpit` (1025, 8025); requests 10m / 32Mi, limits 100m / 128Mi; emptyDir for its data |
| `30-app-deployment.yaml` | Copy of linux-quiz's (2 replicas, spread, `prepare` init container, probes, preStop sleep), plus `MANAGER_PASSWORD`, `SMTP_HOST`, `SMTP_PORT`, `RUN_CHECKER=true`, `RESTOCK_ENV: APP_ENV` (the app maps `uat` → 60 s and `prd` → 900 s; `CHECK_INTERVAL_SECONDS` overrides, for local use) |
| `40-app-service.yaml` | As linux-quiz |
| `50-ingress.yaml` | Host `APP_INGRESS_HOST`; `/mailpit` → mailpit 8025, `/` → app |

`generated-secrets`: `restock-manager password`.

### 4.8 Tests

- **Unit** (`tests/unit.sh`, pytest, SQLite by default and PostgreSQL with `TEST_DATABASE_URL`, as linux-quiz):
  the check (low detection, no duplicate while open, grouping, adding to an existing draft, rejected frees the
  product), the lock (two checks at once run once, on PostgreSQL), approve (sends once, double approve sends
  once, failure → `send_failed`, retry), receive (stock up, movement), simulate (never below zero), CSV import
  (all-or-nothing), login (required everywhere but login and health, rate limit, refuse start without
  password), CSRF.
- **Manifests** (`test_manifests.py`, copied from linux-quiz and adjusted): kinds, spread, the Cluster policy
  tests, no literal password, locked-down containers, Mailpit image pinned by digest and 1 replica on purpose.
- **Integration** (`tests/integration.sh BASE_URL [HOST]`): `/healthz`, `/readyz`, the login page answers, `/`
  redirects to login. The pipeline can't read the password, so it doesn't log in.
- **Acceptance in UAT** (the owner runs it, steps in the README): the full demo flow, then switch off the worker
  with the database primary and approve an order within a minute.

### 4.9 Docs and tracking

- `apps/restock/README.md` as a case study: the problem, before and after, architecture, how a change is
  deployed, what happens when a worker dies, no backups, the **2-minute demo script**, how to read the password,
  local development (`docker-compose.yml` with PostgreSQL, Mailpit and the app; `env.example`).
- `docs/changelog/changelog.md` "Added"; the app's row in the root `README.md`.

## 5. Calls made by Claude (the owner can change any)

- The name `restock` (namespaces `restock-uat`, `restock-prd`).
- A café's supplies as the demo shop.
- Order quantity is a fixed `reorder_qty` per product, editable in the draft.
- Check every 60 s in UAT and 15 min in PRD, plus **Run check now**.
- Demo tools (simulate, reset) on in both UAT and PRD: the whole app is a demo.
- Mailpit's inbox has no login.

## 6. Left to the builder

Page layout and styling, the exact seed products and prices, the email wording, how the timer thread is started
inside gunicorn, migration file structure, the advisory lock key values, and test file layout.

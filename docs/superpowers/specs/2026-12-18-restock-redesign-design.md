# Design: RestockR, a professional look and an in-app guide (`apps/restock/`)

Date: 2026-12-18. Status: **draft, for the owner's approval**. Size: project (every page changes, no new data).

Mockup: the "RestockR — redesign mockup" design canvas (owner's claude.ai artifacts; private to the owner). It shows
the sign-in page, the stock dashboard and the guide. This document is the source of truth where the two differ.

## 1. Intent

Restock works, but it looks like a Bootstrap starter: a grey navbar, plain tables, a bare login form. It is shown to
interviewers, and first impressions count: it should look like software a café would pay for. Someone who opens it
cold should also be able to learn it from the app itself, without the README.

So:

1. **A brand and a look.** The app is called **RestockR** on every page: a logo (a teal tile with a box) and the
   wordmark "Restock**R**" with the R in teal. A dark teal sidebar, a light page, cards, clear status colours.
2. **A guide inside the app.** A **How to use RestockR** page, linked from the sidebar and from a ? button on every
   page: the ordering cycle, a two-minute walkthrough, the words, the order statuses, everyday tasks, common
   questions.
3. **A stock page that reads like a dashboard.** Summary tiles, a banner naming the orders that wait for approval,
   filter buttons, and a days-left bar.

### Goals

- Every page (sign-in, stock, product form, stock change, import, suppliers and its form, orders, order detail,
  audit log, demo tools, the new guide) uses the new layout and look.
- The look matches the mockup: colours, type, sidebar, cards, status chips, buttons.
- Stock page: four tiles (active products; low; waiting approval with their S$ total; on the way = sent orders),
  the approval banner with each draft's supplier and total, filter buttons All / Low / Ordered / OK with counts,
  a days-left bar, rows sorted by days left (soonest first).
- The guide page, its content as in the mockup, true to what the app does.
- Works at phone width: the sidebar turns into a top bar, toolbars wrap, tables scroll sideways.
- The email's sender name becomes "RestockR".

### Non-goals

- No change to what the app does: orders, the check, stock rules, login, audit, health checks stay as they are.
- No database change, no migration, no new setting.
- No rename behind the scenes: the folder, Python package, image, namespaces, Kubernetes names, hostname and the
  CLI stay `restock`.
- No new pages besides the guide; no dark mode; no charts.
- The purchase-order email body keeps its plain layout (email clients ignore most CSS).

### Anti-goals (a failure even if it works)

- Loosening the Content-Security-Policy (`default-src 'self'`) to make the look work: no inline `style=""`, no
  inline `<script>`, no fonts or CSS from another host.
- A page that breaks a test, the smoke test (`tests/integration.sh`) or the CSRF protection.
- Guide text that promises something the app does not do.

## 2. Constraints found in the code

- **CSP** (`restock/security.py`): `default-src 'self'` means inline `style` attributes, inline scripts and Google
  Fonts are all blocked. Every style goes in `static/css/app.css`; dynamic widths (the days-left bar) use classes,
  not `style="width:…"`. Inline `<svg>` with `fill`/`stroke` attributes is allowed.
- **Bootstrap 5 is vendored** (`static/vendor/bootstrap/`) and every form uses its classes through `_macros.html`.
- **Tests read page text and attributes**: `data-sku`, `data-days-left`, "N order(s) waiting for approval",
  inactive products after active ones, `href="/suppliers"`, `<strong>12</strong>` on the stock-change page, and the
  smoke test's `name="csrf_token"` on `/login`. These must keep passing (the order of active rows may change; see 4).
- The nav comes from `NAV` in `restock/__init__.py` through `_nav_context`; the guide is added there.
- Every page needs the login except `/login`, `/healthz`, `/readyz` and static files; the guide stays behind the
  login like the rest.

## 3. Approaches

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Keep Bootstrap 5; theme it with its CSS variables plus one stylesheet (`app.css`); new `base.html` with a sidebar; restyle each template with classes | Least churn: forms, alerts, tabs and the CSRF wiring keep working; tests barely move |
| B | Drop Bootstrap; hand-written CSS for every component | Full control, but every form, alert and tab is redone and retested for no visible gain |
| C | Tailwind with a build step | Adds Node to the image build and a toolchain to maintain, for a dozen small templates |

**Fonts:** the mockup uses Inter (text) and Space Grotesk (headings). Google Fonts' own servers are blocked by the
CSP, so either:

- **self-host** the two fonts as `woff2` files under `static/vendor/fonts/` with their SIL Open Font License
  (about 150 KB, one-time download from the Google Fonts repository, like the vendored Bootstrap), or
- use the **system font stack** (Segoe UI / San Francisco / Roboto), with no new files.

**Picked: self-host** (closest to the mockup), as long as the owner approves the download when the plan reaches it;
if not, the system stack, which changes only `app.css`.

**Done (2026-12-18):** the owner approved; the files sit under `static/vendor/fonts/`, taken from the Fontsource npm
packages (checksums in `static/vendor/SOURCES.md`), about 70 KB together.

**Filter buttons:** plain links (`/?show=low`), filtered on the server. No JavaScript, works with the CSP, easy to
test. (Client-side filtering would need a new script file for no real gain.)

## 4. What gets built

### Layout (`base.html`, `static/css/app.css`, `static/img/`)

- Signed in: a dark teal sidebar (logo, wordmark, the shop name "Tanjong Café", nav with icons, the Orders link
  showing the number of drafts, then at the bottom **How to use RestockR** and **Log out**) and a top bar
  (breadcrumb: shop / page, a ? link to the guide, the user "manager").
- Signed out (`/login`): the split sign-in page from the mockup: brand panel with the product line "Stock that
  reorders itself." and three short facts, the form on the right. The error and "not configured" messages stay.
- Logo as `static/img/logo.svg`, also the favicon.
- Colours (tokens in `app.css`): sidebar `#0F2A2E`, accent `#0E7C74`, logo tile `#2DD4BF`, page `#F4F6F8`, cards
  white with a `#E5E9EE` line; chips Low `#FEF0D7`/`#8A3B05`, Ordered `#DCE8FD`/`#1E3A8A`, OK `#DDF5EC`/`#0D5C44`,
  Inactive `#ECEFF2`/`#374151`, Send failed red, Rejected grey. Every text colour passes 4.5:1.
- Status chips replace Bootstrap badges in `_macros.html` (`status_badge`) and on the orders list, same words.
- Flash messages become cards in the same colours.
- At phone width the sidebar becomes a top bar with the nav wrapping under the logo.

### Stock page

- Title "Stock" with "30 products from 4 suppliers · Last check … · …summary" under it.
- Buttons: Record stock change, Import stock count, Simulate a day of sales, **Run check now** (primary).
- Approval banner when drafts exist: "N order(s) waiting for approval" (today's wording, which a test checks),
  then each draft's supplier and total, and a **Review orders** link to the Waiting tab.
- Tiles: Active products (and across N suppliers), Low stock, Waiting approval (S$ total of drafts), On the way
  (orders with status `sent`).
- Filter links All / Low / Ordered / OK with counts; `?show=` with any other value shows All. Inactive products
  appear only under All.
- Table: Product (name, unit under it), SKU, Stock, Reorder at, Days left (bar + number), Unit cost, Supplier,
  Status, Edit. Days-left bar: 0–7 days in 10 width classes; amber when Low, blue when Ordered, teal when OK.
- Order: active products by days left, soonest first (products with no daily sales after them, by name), then
  inactive products by name. A footer line says how the list is sorted.

### Other pages

Same layout, cards and chips; content and forms unchanged. Orders: tabs become pill tabs; order detail: the
details become a two-column card, the buttons a toolbar. Each page title ends "- RestockR".

### The guide (`/help`, nav label "How to use RestockR")

Sections exactly as the mockup: The ordering cycle (4 steps), Your first two minutes (7 steps + reset note), What
the words mean, Order statuses (incl. Send failed and Rejected), Everyday tasks, Good to know. The check interval is
"every few minutes" (60 s in UAT, 15 min in PRD). The Mailpit link is `/mailpit/`.

### Elsewhere

- `mailer.SENDER` display name: "RestockR <orders@restock.example>".
- README: the name, the new screens, the guide; changelog "Changed" entry.

## 5. Tests (test-first per task)

- New: the guide needs the login and renders its sections; the nav has the guide link; the stock page shows the
  tiles' numbers, the banner's suppliers and totals, `?show=low|ordered|ok` filtering and counts, the sort order;
  the logo and favicon are served.
- New guard: **no template contains a `style=` attribute or an inline `<script>`** (the CSP would block it in the
  browser but not in tests).
- Existing tests keep passing; where one checks the old active-row order by name, it changes to the new order.

## 6. Left to the builder

Exact spacing, icon drawings (inline stroke SVG, from the mockup), the breakpoint (about 768 px), class names, and how
the tile numbers are computed (in the stock route, from the rows already loaded plus one query for drafts and sent
orders).

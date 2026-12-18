# RestockR Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give `apps/restock` the RestockR brand and look from the mockup on every page, a stock dashboard (tiles, banner, filters, days-left bar, new sort), and an in-app guide at `/help`, with no change to what the app does.

**Architecture:** Keep the vendored Bootstrap 5 and theme it: one stylesheet (`static/css/app.css`) with colour tokens and the layout, a new `base.html` with a sidebar and top bar, small Jinja macros for icons and status chips. The stock route computes the dashboard numbers from the rows it already loads plus one query for open orders. The guide is a new blueprint with one static template. Nothing new in the database.

**Tech Stack:** Flask 3.1, Jinja2, Bootstrap 5 (vendored), plain CSS, inline SVG, pytest. Fonts Inter and Space Grotesk as self-hosted `woff2` (only with the owner's yes; else the system font stack).

**Spec:** `docs/superpowers/specs/2026-12-18-restock-redesign-design.md`. Read it first; section numbers below refer to it.

## Global Constraints

- The Content-Security-Policy in `restock/security.py` does not change. No `style="…"` attribute and no inline `<script>` in any template outside `templates/email/`; no CSS, fonts or scripts from another host.
- Brand: product name **RestockR**; wordmark `Restock<span class="brand-r">R</span>`; shop name "Tanjong Café" (`mailer.SHOP_NAME`); page titles end ` - RestockR`.
- Colours (spec §4): sidebar `#0F2A2E`, sidebar active `#1D474D`, accent `#0E7C74`, logo tile `#2DD4BF`, page `#F4F6F8`, card line `#E5E9EE`; chips Low `#FEF0D7`/`#8A3B05`, Ordered `#DCE8FD`/`#1E3A8A`, OK `#DDF5EC`/`#0D5C44`, Inactive `#ECEFF2`/`#374151`.
- Nothing behind the scenes is renamed: folder, package, image, namespaces, hostname, CLI stay `restock`.
- No database change, no new setting, no new Python dependency.
- Existing tests keep passing unchanged, except the ones Task 3 names.
- Branch `feat/restock-redesign`; commits `feat(restock): …` / `docs(restock): …`; **no AI attribution lines**.
- Tests: `bash apps/restock/tests/unit.sh` (SQLite); a single file with `bash apps/restock/tests/unit.sh tests/test_layout.py`.

## Review Focus

1. **A phone-width browser** (375 px): the sidebar must turn into a top bar and nothing may need sideways scrolling except tables. Not unit-testable; checked by eye in Task 6.
2. **An empty shop** (after deleting every product, or before seeding): the stock page shows zero tiles and "No products yet." under every filter, not a division error. Test `test_stock_page_empty_shop` in Task 3.
3. **`?show=` with junk** (`?show=<script>`, `?show=LOW`, `?show=`): shows All, never echoes the value. Test `test_stock_filter_unknown_shows_all` in Task 3.
4. **The guide drifting from the app**: a button the guide names must exist. Test `test_help_names_real_buttons` in Task 5.
5. **A browser with the CSP on**: a stray `style=` would leave a page unstyled only in the browser, never in tests. Test `test_templates_have_no_inline_style_or_script` in Task 1.

---

## File map

| File | Change |
|---|---|
| `app/restock/static/css/app.css` | Rewritten: tokens, fonts, layout, sidebar, cards, chips, tiles, bars, login, responsive |
| `app/restock/static/img/logo.svg` | New: the logo (also the favicon) |
| `app/restock/static/vendor/fonts/` | New (if approved): `inter-latin-wght-normal.woff2`, `space-grotesk-latin-wght-normal.woff2`, `OFL.txt` |
| `app/restock/templates/base.html` | Rewritten: signed-in layout (sidebar, top bar) and signed-out layout |
| `app/restock/templates/_icons.html` | New: `icon(name)` macro, inline stroke SVGs |
| `app/restock/templates/_macros.html` | `status_badge` → chips; new `order_chip(po)` |
| `app/restock/__init__.py` | `NAV` gains icons; `_nav_context` adds the draft count; registers the help blueprint |
| `app/restock/blueprints/stock/routes.py` | `index()` computes tiles, banner, filter, sort |
| `app/restock/services/stock.py` | New pure helpers `sort_stock_rows`, `filter_stock_rows`, `count_by_status` |
| `app/restock/filters.py` | New filter `days_bar` |
| `app/restock/blueprints/help/` | New blueprint, `GET /help` |
| `app/restock/templates/help/index.html` | New: the guide |
| every other template | Restyled with the new classes; titles end ` - RestockR` |
| `app/restock/services/mailer.py` | `SENDER = "RestockR <orders@restock.example>"` |
| `tests/test_layout.py`, `tests/test_help.py` | New |
| `tests/test_stock_pages.py` | New dashboard tests; the order test adjusted |
| `README.md`, `docs/changelog/changelog.md` | Name, screens, guide; "Changed" entry |

---

### Task 1: Brand, theme and layout

**Files:**
- Create: `static/img/logo.svg`, `templates/_icons.html`, `tests/test_layout.py`, (if approved) `static/vendor/fonts/*`
- Modify: `static/css/app.css`, `templates/base.html`, `templates/_macros.html`, `restock/__init__.py`, the `{% block title %}` line of every page template

**Interfaces:**
- Produces: `NAV: list[tuple[str, str, str]]` = (label, endpoint, icon name), labels "Stock", "Orders", "Suppliers", "Audit log", "Demo tools"; context keys `logged_in`, `nav_items` (now 3-tuples), `show_logout`, `waiting_orders: int` (drafts; 0 when signed out, no query then); macro `icon(name, size=18)` in `_icons.html` for names `stock`, `orders`, `suppliers`, `audit`, `demo`, `help`, `logout`, `search`, `refresh`, `check`; macro `status_badge(status)` now renders `<span class="chip chip-{status}">Label</span>` with the same labels (OK, Low, Ordered, Inactive); macro `order_chip(po)` for draft → "Waiting", sent → "Sent", send_failed → "Send failed", rejected → "Rejected", received → "Received" with classes `chip-draft`, `chip-sent`, `chip-failed`, `chip-rejected`, `chip-received`. Base layout classes later tasks use: `app-sidebar`, `app-main`, `page-head`, `card-panel`, `btn-accent`, `chip`.

- [ ] **Step 1: Fonts (owner decision).** Ask the owner to approve downloading `latin-wght-normal.woff2` for Inter and for Space Grotesk from Fontsource (`https://cdn.jsdelivr.net/fontsource/fonts/inter:vf@latest/latin-wght-normal.woff2`, `…/space-grotesk:vf@latest/latin-wght-normal.woff2`, about 50 KB and 30 KB) and the SIL OFL 1.1 text. Yes: save them under `static/vendor/fonts/` with the names in the file map and declare them with `@font-face` in `app.css`. No: use `system-ui, "Segoe UI", Roboto, sans-serif` for both and skip the folder.

- [ ] **Step 2: Write the failing tests** in `tests/test_layout.py`:

```python
def test_templates_have_no_inline_style_or_script():
    # templates/email/ is excluded: email clients need inline styles and the CSP does not apply there.
    for path in TEMPLATES.rglob("*.html"):
        if "email" in path.parts: continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\sstyle\s*=", text), path
        assert not re.search(r"<script(?![^>]*\bsrc=)", text), path

def test_logo_served_and_used_as_favicon(client):
    assert client.get("/static/img/logo.svg").status_code == 200
    assert 'rel="icon" href="/static/img/logo.svg"' in client.get("/login").get_data(as_text=True)

@pytest.mark.parametrize("path", ["/", "/orders", "/suppliers", "/audit", "/demo", "/stock/change", "/stock/import", "/products/new"])
def test_every_page_uses_the_layout(logged_in, db_session, path):
    html = logged_in.get(path).get_data(as_text=True)
    assert 'class="app-sidebar"' in html and "Restock<span class=\"brand-r\">R</span>" in html
    assert re.search(r"<title>[^<]+ - RestockR</title>", html)

def test_sidebar_marks_current_page_and_counts_drafts(logged_in, db_session):
    # one draft via make_draft
    html = logged_in.get("/").get_data(as_text=True)
    assert 'aria-current="page"' in html.split("Stock</a>")[0].rsplit("<a", 1)[1]
    assert 'data-nav-count="orders">1<' in html

def test_signed_out_pages_have_no_sidebar(client):
    assert "app-sidebar" not in client.get("/login").get_data(as_text=True)
```

- [ ] **Step 3: Run them.** `bash apps/restock/tests/unit.sh tests/test_layout.py` → FAIL (no logo, old layout, old titles).

- [ ] **Step 4: Implement.** Logo SVG = the mockup's (36×36 `#2DD4BF` tile with `rx=10`, the box path in `#0F2A2E`, `stroke-width` 2.2). `base.html`: `{% if logged_in %}` sidebar + top bar (breadcrumb `Tanjong Café / {% block crumb %}{% endblock %}`, a `?` link to `url_for('help.index')` if that endpoint exists, `aria-label="Help: how to use RestockR"`, user "manager"); else a bare `<main>` for the login page. Flash messages keep their `alert-*` classes (tests and Bootstrap rely on them); restyle them in CSS. The Orders nav item shows `<span class="nav-count" data-nav-count="orders">{{ waiting_orders }}</span>` when `waiting_orders`. `app.css`: Bootstrap variable overrides on `:root` (`--bs-primary` → accent, `--bs-body-bg`, `--bs-body-font-family`, `--bs-border-color`), then the layout classes; sidebar stacks above the content below 768 px. Change every page's title block from `X - Restock` to `X - RestockR`.

- [ ] **Step 5: Run the whole suite.** `bash apps/restock/tests/unit.sh` → all pass (existing tests look for status words and `alert` text, which stay).

- [ ] **Step 6: Commit** `feat(restock): RestockR brand, theme and sidebar layout`.

### Task 2: Sign-in page

**Files:** Modify `templates/auth/login.html`, `static/css/app.css`; Test `tests/test_auth.py`

**Interfaces:** Consumes the signed-out branch of `base.html` and `icon()` from Task 1.

- [ ] **Step 1: Write the failing test** `test_login_page_is_branded`: GET `/login` contains `Stock that reorders itself.`, `class="login-brand"`, `name="csrf_token"`, a `<label for=` for both fields, and the button text `Sign in`. Existing tests on "Wrong user name or password." and the "not configured" message must keep passing.
- [ ] **Step 2: Run it** → FAIL.
- [ ] **Step 3: Implement** the split page from the mockup: brand panel (logo 48 px, wordmark, heading, one sentence "RestockR spots what's running low, drafts the purchase order and emails your supplier once you approve.", three facts with a check icon: "One draft order per supplier, ready to review", "Nothing is sent until you approve it", "Every step recorded in the audit log"); form panel: "Sign in", "Tanjong Café · stock and ordering", the form (field names, `next`, CSRF unchanged), button "Sign in", footnote "Demo shop. Orders are emailed only to a test inbox, never to real suppliers." Panels stack below 768 px.
- [ ] **Step 4: Run** `bash apps/restock/tests/unit.sh tests/test_auth.py` → PASS; then `bash apps/restock/tests/integration.sh` is unaffected (it checks status codes and `csrf_token` only).
- [ ] **Step 5: Commit** `feat(restock): branded sign-in page`.

### Task 3: Stock dashboard

**Files:** Modify `services/stock.py`, `filters.py`, `blueprints/stock/routes.py`, `templates/stock/index.html`, `static/css/app.css`; Test `tests/test_stock_pages.py`, `tests/test_stock_service.py`

**Interfaces:**
- Produces in `restock/services/stock.py` (rows are today's `(product, status, days_left)` tuples):
  - `STOCK_FILTERS = ("low", "ordered", "ok")`
  - `sort_stock_rows(rows) -> list` — active rows by `(days_left is None, days_left or 0, name.casefold())`, then inactive rows by name.
  - `filter_stock_rows(rows, show: str | None) -> list` — `show` in `STOCK_FILTERS` keeps rows of that status; anything else returns all rows.
  - `count_by_status(rows) -> dict[str, int]` — keys `all`, `low`, `ordered`, `ok` (inactive count only in `all`).
- Produces in `restock/filters.py`: Jinja filter `days_bar(left: float | None) -> int` = `0` for `None`, else `min(10, round(left / 7 * 10))`; CSS classes `bar-0` … `bar-10` set widths 0 %…100 %, coloured by the row's chip class.
- Template context from `index()`: `rows` (filtered, sorted), `show` (the valid filter or `"all"`), `counts`, `tiles = {"active": int, "suppliers": int, "low": int, "waiting": int, "waiting_total": Decimal, "on_the_way": int}`, `drafts: list[PurchaseOrder]` (status `draft`, oldest first), `last_check_at`, `last_check_summary`. `waiting` stays in the context (same value as `tiles["waiting"]`).

- [ ] **Step 1: Write the failing tests:**
  - `test_sort_stock_rows` (service): rows with days 5.0, 1.0, `None`, and an inactive one → order 1.0, 5.0, None, inactive.
  - `test_stock_rows_sorted_by_days_left` (page): `html.index('data-sku="B"') < html.index('data-sku="A"') < html.index('data-sku="ZERO"') < html.index('data-sku="OFF"')`.
  - `test_stock_filter_low_shows_only_low`: products LOW (stock 1, point 5), ORD (low but on a draft), OK1 (stock 50), OFF (inactive); `/?show=low` has `data-sku="LOW"` only; `/?show=ordered` has `ORD` only; `/?show=ok` has `OK1` only; `aria-current="true"` on the chosen filter link.
  - `test_stock_filter_unknown_shows_all`: for `?show=<script>`, `?show=LOW`, `?show=` all four SKUs appear and the raw value is not in the page.
  - `test_stock_tiles_and_banner`: two suppliers, a draft each (totals S$40.00 and S$7.00), one `sent` order → `data-tile="waiting">2<`, `data-tile="waiting-total">S$47.00<`, `data-tile="on-the-way">1<`, `"2 orders waiting for approval"`, both supplier names inside `class="approval-banner"`, and a link to `/orders?tab=waiting`.
  - `test_days_left_bar`: a product with 3.5 days left → `bar-5` in its row; `test_days_left_shows_dash_for_zero_sales` keeps passing (`data-days-left="—"`).
  - `test_stock_page_empty_shop`: no products → every tile `>0<`, "No products yet." for `/` and `/?show=low`.
  - Adjust `test_inactive_products_listed_last_with_badge_and_edit_link` only if it relies on name order among active rows (it compares an active and an inactive row, so it should pass as is).
- [ ] **Step 2: Run them** → FAIL.
- [ ] **Step 3: Implement** the three service helpers and `days_bar`, then `index()`: build rows as today, `counts = count_by_status(rows)`, filter, sort; tiles from the unfiltered rows (`suppliers` = distinct supplier ids of active products) plus one query for open orders (`status in ("draft", "sent")`), `waiting_total = sum(po.total for po in drafts)`. Template per spec §4 "Stock page": head (title, "N products from M suppliers · Last check …"), the four buttons (forms and CSRF as today), banner `class="approval-banner"`, four tiles with `data-tile` on the number, filter links `data-filter` with counts, the table (`data-sku` and `data-days-left` kept on each row, Product with unit under it, `bar-N` bar, chips, Edit link), footer "Showing N of M · sorted by days left, soonest first".
- [ ] **Step 4: Run** `bash apps/restock/tests/unit.sh tests/test_stock_pages.py tests/test_stock_service.py` → PASS, then the whole suite.
- [ ] **Step 5: Commit** `feat(restock): stock dashboard with tiles, filters and days-left bars`.

### Task 4: The other pages

**Files:** Modify `templates/orders/index.html`, `orders/detail.html`, `suppliers/index.html`, `suppliers/form.html`, `stock/change.html`, `stock/import.html`, `stock/product_form.html`, `audit/index.html`, `demo/index.html`, `static/css/app.css`; Test `tests/test_order_pages.py`

**Interfaces:** Consumes `order_chip(po)`, `icon()`, `card-panel`, `page-head` from Task 1. Field names, form actions, CSRF fields, button texts and the `?tab=` keys do not change.

- [ ] **Step 1: Write the failing tests** in `tests/test_order_pages.py`: `test_orders_list_uses_chips_and_pill_tabs` (a draft shows `chip-draft` and "Waiting"; the tab links keep `?tab=waiting|sent|received|rejected` and the active one has `aria-current="page"`); `test_order_detail_toolbar` (a draft's page has `class="order-toolbar"` holding "Approve and send" and "Reject", and the details in `class="order-facts"`).
- [ ] **Step 2: Run them** → FAIL.
- [ ] **Step 3: Implement.** Each page: a `page-head` (h1 + actions), content in `card-panel`s, tables in a scrolling box with the same columns, Bootstrap form classes kept (`_macros.field` unchanged). Orders: tabs as pill links. Order detail: facts as a two-column `<dl class="order-facts">`, the action forms in `order-toolbar`, the email in a card. Demo tools page title "Demo tools", same three sections.
- [ ] **Step 4: Run the whole suite** → PASS (every existing page test).
- [ ] **Step 5: Commit** `feat(restock): restyle orders, suppliers, stock forms, audit and demo pages`.

### Task 5: The guide

**Files:** Create `blueprints/help/__init__.py`, `blueprints/help/routes.py`, `templates/help/index.html`, `tests/test_help.py`; Modify `restock/__init__.py` (register), `templates/base.html` (sidebar link)

**Interfaces:** Produces endpoint `help.index` at `GET /help`; the sidebar's bottom link "How to use RestockR" and the top bar's `?` (Task 1 shows the `?` only when `help.index` exists).

- [ ] **Step 1: Write the failing tests** in `tests/test_help.py`:
  - `test_help_needs_login`: anonymous GET `/help` → 302 to `/login?next=%2Fhelp`.
  - `test_help_page_sections`: the six `<h2>` texts "The ordering cycle", "Your first two minutes", "What the words mean", "Order statuses", "Everyday tasks", "Good to know"; and `href="/mailpit/"`.
  - `test_help_linked_from_layout`: on `/`, `href="/help"` appears twice (sidebar and `?`), and on `/help` the sidebar link has `aria-current="page"`.
  - `test_help_names_real_buttons`: every button the guide names in `<b>…</b>` from this list appears on its page: "Run check now", "Simulate a day of sales", "Record stock change", "Import stock count" on `/`; "Approve and send", "Reject" on a draft's page; "Mark received" on a sent order's page; "Reset demo data" on `/demo`.
- [ ] **Step 2: Run them** → FAIL.
- [ ] **Step 3: Implement** the blueprint (same pattern as `blueprints/audit`) and the template with the mockup's text (spec §4 "The guide"): the check runs "every few minutes"; "Every few minutes it compares each product's stock with its reorder point. You can also press **Run check now**."; the rest verbatim from the mockup's Help screen, "RestockR" for the name. Content in `card-panel`s; the 4-step cycle as a grid that becomes one column below 768 px.
- [ ] **Step 4: Run** `bash apps/restock/tests/unit.sh tests/test_help.py tests/test_layout.py` → PASS, then the whole suite.
- [ ] **Step 5: Commit** `feat(restock): in-app guide at /help`.

### Task 6: Sender name, docs, and checking it by eye

**Files:** Modify `services/mailer.py`, `README.md`, `docs/changelog/changelog.md`

- [ ] **Step 1:** `SENDER = "RestockR <orders@restock.example>"` (`test_mailer` compares with the constant, so it keeps passing).
- [ ] **Step 2: README:** the name RestockR in the intro (with "the app's folder, image and hostname stay `restock`"), the pages table (add **How to use RestockR** `/help`; Stock page: tiles, banner, filters, sort), the 2-minute demo mentions the guide. Changelog "Changed": one entry, Why/Behavior/Constraints, as in the file's other entries.
- [ ] **Step 3: Run the whole suite** `bash apps/restock/tests/unit.sh` → all pass; `bash scripts/lint.sh` → clean.
- [ ] **Step 4: Look at it.** Run the app locally (`cd apps/restock && docker compose up -d --build`), sign in, and check each page at 1440 px and 375 px wide against the mockup: no unstyled page (the CSP is on there), sidebar becomes a top bar, tables scroll, chips readable. Fix what's off, re-run the suite.
- [ ] **Step 5: Commit** `docs(restock): RestockR name, screens and guide in README and changelog`, push the branch, open the PR (Summary / Validation / Impact; no AI attribution).

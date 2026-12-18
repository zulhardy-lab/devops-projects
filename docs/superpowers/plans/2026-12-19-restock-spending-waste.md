# RestockR Spending and Waste Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a Spending page to `apps/restock` (spend by period, supplier and product, on-time deliveries, stock value, waste), let the manager record waste with a reason, and load the demo shop with 13 weeks of history.

**Architecture:** Waste is a new kind of `stock_movements` row (migration `0002`). A read-only service, `services/spending.py`, works out every figure in Python from the rows of the period, so SQLite and PostgreSQL give the same Decimals. A new blueprint renders `/spending` on the server, with the chart as small inline SVGs. `services/sample_history.py` adds the history when the demo shop is seeded.

**Tech Stack:** Flask 3.1, SQLAlchemy 2.1, Alembic 1.20 (Flask-Migrate), WTForms 3.3, Jinja2, vendored Bootstrap 5, plain CSS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-19-restock-spending-waste-design.md`. Read it first; "§" below refers to it. Mockup: <https://claude.ai/artifact/UMzPQUoF5NEqNfhHJZ7cSF> (private to the owner; the spec wins where they differ).

## Global Constraints

- The Content-Security-Policy in `restock/security.py` does not change. No `style="…"`, no inline `<script>`, no new JavaScript, nothing loaded from another host.
- No new Python dependency, no new setting, no change to `.github/`, `k8s/` or the Dockerfile.
- Money is `Decimal` end to end, shown with the `money` filter (`S$1,234.50`). Days, weeks (from Monday) and months are Singapore ones (`config.DISPLAY_TIMEZONE`); the database stores UTC, and naive datetimes read back from SQLite are UTC.
- Stock changes only through `lock_products` then `apply_change`. The one exception is the sample history (Task 5), which adds ledger rows that cancel out and never touches `Product.stock`.
- New columns are nullable: old pods keep writing movements while the new version rolls out.
- Existing tests keep passing unchanged, except the ones Task 5 names.
- Paths below are relative to `apps/restock/` unless they start with `docs/`; `app/restock/` is the Python package.
- Branch `feat/restock-spending`. Commits `feat(restock): …` / `docs(restock): …`, authored by the repository's Git user, with **no AI attribution lines**. Never merge; the owner does.
- Tests: from `apps/restock`, `python -m pytest -p no:cacheprovider <files> -q` in a virtual environment with `app/requirements.txt`, `pytest` and `pyyaml` (or `bash tests/unit.sh <files>`, which builds one). Baseline on 2026-12-19: 228 passed, 2 skipped. Run the full suite as two halves at the same time.

## Review Focus

1. **`?period=` with junk** (`?period=<script>`, `?period=WEEK`, `?period=`): shows the month and never echoes the value. Test `test_unknown_period_shows_month`, Task 4.
2. **A period whose orders cost nothing** (free samples at S$0.00): shares and bars show 0 without a division error. Test `test_free_goods_do_not_divide_by_zero`, Task 3.
3. **A product moved to another supplier after it was ordered**: past spend stays with the supplier the order went to. Test `test_supplier_spend_follows_the_order`, Task 3.
4. **Product and supplier names with `<`, `&` or quotes**: shown as text in the tables and the chart. Test `test_names_are_escaped`, Task 4.
5. **A waste entry sent with the wrong kind** (reason picked, Kind left on Sale): refused, stock unchanged, nothing recorded as a sale. Test `test_reason_without_waste_is_refused`, Task 2.

---

## File map

| File | Change |
|---|---|
| `app/migrations/versions/0002_waste.py` | New: waste reason, unit cost, constraints |
| `app/restock/models/_types.py`, `models/ledger.py` | `WASTE_REASONS`, the `waste` movement reason, two columns, two constraints |
| `app/restock/services/stock.py` | `record_waste` |
| `app/restock/blueprints/stock/forms.py`, `routes.py`, `templates/stock/change.html` | Waste in the stock change form |
| `app/restock/services/periods.py` | New: Singapore days, spans and comparisons (no database) |
| `app/restock/services/spending.py` | New: every figure on the page (reads only) |
| `app/restock/blueprints/spending/__init__.py`, `routes.py` | New: `GET /spending` |
| `app/restock/templates/spending/index.html` | New |
| `app/restock/templates/_icons.html`, `app/restock/__init__.py` | Icon `spending`; nav entry; blueprint |
| `app/restock/templates/stock/index.html`, `blueprints/stock/routes.py` | Tile "Spent this month" |
| `app/restock/static/css/app.css` | Chart, share bars, tile grids |
| `app/restock/services/sample_history.py`, `services/seed.py` | New: 13 weeks of orders and waste, called by the seed |
| `app/restock/templates/help/index.html`, `README.md`, `docs/changelog/changelog.md` | Guide and docs |
| `tests/test_waste.py`, `test_periods.py`, `test_spending.py`, `test_spending_page.py`, `test_sample_history.py` | New |
| `tests/test_migrations.py`, `test_layout.py`, `test_help.py`, `test_seed.py`, `test_order_pages.py` | Extended |

---

### Task 1: Waste in the ledger

**Files:**
- Create: `app/migrations/versions/0002_waste.py`, `tests/test_waste.py`
- Modify: `app/restock/models/_types.py`, `app/restock/models/ledger.py`, `app/restock/services/stock.py`
- Test: `tests/test_waste.py`, `tests/test_migrations.py`

**Interfaces:**
- Produces: `WASTE_REASONS: dict[str, str]` in `models/_types.py` = `{"expired": "Expired", "damaged": "Damaged", "spilled": "Spilled or made wrong", "other": "Other"}`; `MOVEMENT_REASONS` gains `"waste"`; `StockMovement.waste_reason: str | None`, `StockMovement.unit_cost: Decimal | None`; `stock.record_waste(product: Product, quantity: int, waste_reason: str, note: str | None = None, actor: str = "manager") -> StockMovement` (does not commit; the caller holds the product lock, as for `record_sale`).

- [ ] **Step 1: Write the failing service tests** in `tests/test_waste.py` (use `make_supplier`, `make_product` from `tests.helpers`):

```python
def test_waste_takes_stock_out_and_keeps_the_cost(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10, unit_cost=Decimal("2.80"))
    movement = stock.record_waste(product, 4, "expired", "mouldy")
    db_session.flush()
    product.unit_cost = Decimal("9.99")
    db_session.commit()
    assert product.stock == 6
    assert (movement.change, movement.stock_after, movement.reason) == (-4, 6, "waste")
    assert (movement.waste_reason, movement.unit_cost, movement.note) == ("expired", Decimal("2.80"), "mouldy")

@pytest.mark.parametrize("quantity, reason", [(0, "expired"), (-1, "expired"), (1, ""), (1, "stolen")])
def test_waste_refuses_bad_input(db_session, quantity, reason): ...
    # raises StockError; product.stock unchanged; no StockMovement

def test_waste_cannot_go_below_zero(db_session): ...
    # stock=3, waste 4 -> StockError "Only 3 of … in stock."; stock still 3

def test_check_orders_a_product_that_waste_made_low(db_session): ...
    # stock=6, reorder_point=5: waste 1, then run_check("manager").products_added == 1
```

- [ ] **Step 2: Write the failing migration test** in `tests/test_migrations.py`, `test_waste_migration_up_and_down(monkeypatch, database_url)`. It must run on SQLite and on PostgreSQL, so it first empties the database (`db.drop_all()`, `DROP TABLE IF EXISTS alembic_version`) and does the same at the end. Sequence and assertions:
  1. `upgrade(revision="0001_initial")`; insert a supplier, a product and a `sale` movement with raw SQL.
  2. `upgrade()`: the sale row is still there with `waste_reason` and `unit_cost` NULL.
  3. A raw insert of a `sale` that names only the old columns succeeds (an old pod during the rollout).
  4. `IntegrityError` for each of: `waste` without a reason; `waste` without a unit cost; `waste` with `change = 1`; `sale` with a waste reason; `waste` with reason `stolen`.
  5. Insert a valid waste row (`expired`, 2.50, note `mouldy`) and one with a 200-character note. `downgrade(revision="0001_initial")`: they are `adjustment` rows; the first note is `Waste (expired): mouldy`, the second is 200 characters long; both columns are gone.

- [ ] **Step 3: Run** `python -m pytest -p no:cacheprovider tests/test_waste.py tests/test_migrations.py -q`. Expected: FAIL (`record_waste` missing; no revision after `0001_initial`).

- [ ] **Step 4: Models.** In `ledger.py` add `waste_reason: String(16)` nullable and `unit_cost: Numeric(10, 2)` nullable, plus two named constraints, identical in the model and the migration:
  - `ck_stock_movements_waste_reason`: `waste_reason IN ('expired', 'damaged', 'spilled', 'other')` (a NULL passes), through `one_of("waste_reason", tuple(WASTE_REASONS), …)`;
  - `ck_stock_movements_waste_fields`: `(reason = 'waste' AND waste_reason IS NOT NULL AND unit_cost IS NOT NULL AND change < 0) OR (reason <> 'waste' AND waste_reason IS NULL AND unit_cost IS NULL)`.

- [ ] **Step 5: Migration** `0002_waste` (`down_revision = "0001_initial"`). Use `op.batch_alter_table("stock_movements")`: SQLite rebuilds the table and keeps the other constraints, PostgreSQL alters it in place (tried on SQLite on 2026-12-19). Upgrade: add both columns, drop and recreate `ck_stock_movements_reason` with `'waste'` added, create the two constraints. Write the SQL text out in the migration; do not import it from the models, which will change later. Downgrade: first

```python
op.execute(
    "UPDATE stock_movements SET note = substr('Waste (' || waste_reason || ')' || "
    "CASE WHEN note IS NULL OR note = '' THEN '' ELSE ': ' || note END, 1, 200), "
    "reason = 'adjustment', waste_reason = NULL, unit_cost = NULL WHERE reason = 'waste'"
)
```

  then, in a batch, drop the two new constraints, restore the old reason constraint and drop both columns.

- [ ] **Step 6: Implement `record_waste`** in `services/stock.py`. Messages: `Quantity must be at least 1.` and `Choose a waste reason.`. Take stock out through `apply_change(product, -quantity, "waste", actor, note or None)`, then set the two fields on the returned movement before anything flushes.

- [ ] **Step 7: Run** the Step 3 command. Expected: PASS. Then `tests/test_stock_service.py tests/test_models.py tests/test_cli.py tests/test_checker.py`. Expected: PASS.

- [ ] **Step 8: Commit** `feat(restock): record waste in the stock ledger`.

---

### Task 2: Waste in the stock change form

**Files:**
- Modify: `app/restock/blueprints/stock/forms.py`, `app/restock/blueprints/stock/routes.py` (`change`), `app/restock/templates/stock/change.html`
- Test: `tests/test_waste.py`

**Interfaces:**
- Consumes: `record_waste`, `WASTE_REASONS` (Task 1).
- Produces: POST `/stock/change` accepts `kind=waste` and `waste_reason`; audit action `stock.wasted`.

- [ ] **Step 1: Write the failing tests:**

```python
def test_record_waste_from_the_form(logged_in, db_session): ...
    # stock=10; POST kind=waste, quantity=4, waste_reason=expired -> 302
    # stock 6; one movement with reason "waste" and waste_reason "expired"
    # audit entry action "stock.wasted", target = SKU, details "4 expired, now 6"
    # following the redirect shows "Recorded 4 of CB-1KG as waste."

def test_waste_needs_a_reason(logged_in, db_session): ...
    # waste_reason="" -> 200, "Choose a reason for the waste." after name="waste_reason"; stock 10

@pytest.mark.parametrize("kind, note", [("sale", ""), ("adjustment", "recount")])
def test_reason_without_waste_is_refused(logged_in, db_session, kind, note): ...
    # waste_reason=expired -> 200, "A reason is only for waste. Set Kind to Waste, or clear the reason."
    # stock unchanged, no StockMovement

@pytest.mark.parametrize("quantity", ["0", "-4"])
def test_waste_quantity_must_be_positive(logged_in, db_session, quantity): ...
    # 200, "Waste must be at least 1."

def test_waste_more_than_stock_is_a_form_error(logged_in, db_session): ...
    # stock=1, quantity=5 -> 200, "Only 1"; stock 1
```

- [ ] **Step 2: Run** `python -m pytest -p no:cacheprovider tests/test_waste.py -q`. Expected: the new tests FAIL.

- [ ] **Step 3: Form.** Kind gains `("waste", "Waste (thrown away)")` as the third choice. New field after it: `waste_reason = SelectField("Waste reason", default="", choices=[("", "Choose a reason"), *WASTE_REASONS.items()])`, in the file's `SelectChoice` style. Two traps: do not add `Optional()`, because it stops the chain and the inline validator never runs on an empty value; keep `default=""`, so a post without the field (the existing tests) stays valid. `validate_quantity` covers both kinds; `validate_waste_reason` holds the two messages above.

- [ ] **Step 4: Route and template.** `change()` gets a `waste` branch. The field order is Product, Kind, Waste reason, Quantity, Note; the help text under the reason is `Only for waste.`.

- [ ] **Step 5: Run** `python -m pytest -p no:cacheprovider tests/test_waste.py tests/test_stock_pages.py tests/test_layout.py -q`. Expected: PASS, with `test_stock_pages.py` unchanged.

- [ ] **Step 6: Commit** `feat(restock): record waste from the stock change form`.

---

### Task 3: The figures

**Files:**
- Create: `app/restock/services/periods.py`, `app/restock/services/spending.py`, `tests/test_periods.py`, `tests/test_spending.py`
- Modify: `tests/helpers.py` (add `make_received`)

**Interfaces:**
- Produces, `services/periods.py` (no database):

```python
PERIODS = ("week", "month", "quarter")

@dataclass(frozen=True)
class Span:            # both days included
    first: date
    last: date
    def __contains__(self, day: date) -> bool: ...

@dataclass(frozen=True)
class Bucket:          # one bar
    span: Span
    label: str         # "" when the axis skips it
    name: str          # tooltip and hidden table: "14 Dec" or "Week of 14 Dec"

def local_day(value: datetime) -> date            # naive means UTC
def local_today() -> date
def utc_bounds(span: Span) -> tuple[datetime, datetime]   # aware UTC, [start, end)
def week_to_date(today: date) -> Span
def month_to_date(today: date) -> Span
def same_days_last_week(today: date) -> Span
def same_days_last_month(today: date) -> Span
def period_span(key: str, today: date) -> Span    # ends today; quarter = Monday 12 weeks ago to today
def buckets(key: str, today: date) -> list[Bucket]   # week 7 days, month every day of the month, quarter 13 weeks
```

  Labels: week `Mon 14`; month the day number for 1, 5, 10, 15, 20, 25, 30; quarter `21 Sep` on every third week, starting with the first.

- Produces, `services/spending.py` (reads only, never commits):

```python
TOP = 5
PLOT_HEIGHT = 180

@dataclass(frozen=True)
class Summary:
    today: Decimal; today_orders: int
    week: Decimal; week_change: int | None       # rounded percent; None = no spend in the earlier days
    month: Decimal; month_change: int | None
    arriving: Decimal; arriving_orders: int      # status "sent"
    wasted: Decimal; waste_share: Decimal | None   # percent of this month's spend, 1 decimal; None = no spend
    stock_value: Decimal

@dataclass(frozen=True)
class Bar:
    label: str; name: str; amount: Decimal
    height: int          # 0..PLOT_HEIGHT, rounded; at least 2 when amount > 0
    peak: bool           # only the first highest bar, and never when every bar is 0

@dataclass(frozen=True)
class SupplierRow:
    name: str; spend: Decimal; share: int; orders: int; on_time: int

@dataclass(frozen=True)
class ProductRow:
    name: str; unit: str; quantity: int; amount: Decimal

@dataclass(frozen=True)
class ReasonRow:
    label: str; amount: Decimal
    width: int           # 0..100, against the biggest reason

@dataclass(frozen=True)
class Breakdown:
    span: Span; total: Decimal; bars: list[Bar]; ticks: list[int]   # [top, top / 2, 0]
    suppliers: list[SupplierRow]; products: list[ProductRow]
    wasted: Decimal; waste_share: Decimal | None
    reasons: list[ReasonRow]; wasted_products: list[ProductRow]

def axis_top(highest: Decimal) -> int      # smallest of 2, 4, 6, 8, 10 x 10^n (n >= 1) that is >= highest; 20 for 0
def month_spend(today: date) -> Decimal
def summary(today: date) -> Summary
def breakdown(key: str, today: date) -> Breakdown
```

- Produces, `tests/helpers.py`: `make_received(session, supplier, items, received_at: datetime, sent_at: datetime | None = None) -> PurchaseOrder`; `items` is a list of (product, quantity); `sent_at` defaults to `received_at` minus the supplier's lead time.

- [ ] **Step 1: Write the failing tests** in `tests/test_periods.py`:

```python
def test_local_day_uses_singapore_midnight():
    assert local_day(datetime(2026, 12, 18, 15, 59, tzinfo=timezone.utc)) == date(2026, 12, 18)   # 23:59
    assert local_day(datetime(2026, 12, 18, 16, 0)) == date(2026, 12, 19)                         # 00:00, naive UTC

def test_utc_bounds():
    assert utc_bounds(Span(date(2026, 12, 19), date(2026, 12, 19))) == (
        datetime(2026, 12, 18, 16, tzinfo=timezone.utc), datetime(2026, 12, 19, 16, tzinfo=timezone.utc))

@pytest.mark.parametrize("today, week, last_week", [
    (date(2026, 12, 14), (14, 14), (7, 7)),     # Monday
    (date(2026, 12, 20), (14, 20), (7, 13)),    # Sunday
])
def test_weeks_start_on_monday(today, week, last_week): ...   # day numbers of first and last

@pytest.mark.parametrize("today, first, last", [
    (date(2026, 12, 19), date(2026, 11, 1), date(2026, 11, 19)),
    (date(2026, 12, 31), date(2026, 11, 1), date(2026, 11, 30)),
    (date(2027, 1, 5), date(2026, 12, 1), date(2026, 12, 5)),
    (date(2028, 3, 30), date(2028, 2, 1), date(2028, 2, 29)),
])
def test_same_days_last_month(today, first, last): ...

@pytest.mark.parametrize("key, count", [("week", 7), ("month", 31), ("quarter", 13)])
def test_buckets_cover_the_period_without_gaps(key, count): ...
    # today = 2026-12-19: len == count; each bucket starts the day after the previous one ends;
    # the first starts on period_span(key, today).first; today is in exactly one
```

- [ ] **Step 2: Write the failing tests** in `tests/test_spending.py`, with `TODAY = date(2026, 12, 19)` passed in (never the clock):

```python
def test_only_received_orders_are_spend(db_session): ...
    # one order in each status, 10 x S$12.50 each, dated today: summary.today == 125.00, today_orders == 1,
    # arriving == 125.00, arriving_orders == 1

def test_spend_falls_on_the_singapore_day(db_session): ...
    # received 2026-12-18 15:30 UTC (23:30) and 16:30 UTC (00:30): today counts only the second

def test_past_figures_survive_a_price_change(db_session): ...
    # a received order and a waste entry; set product.unit_cost to 99: month and wasted unchanged; stock_value changes

def test_comparisons(db_session): ...
    # this week 150, the same days last week 100 -> week_change == 50; last week's Sunday is not counted
    # no spend in the same days last month -> month_change is None

def test_breakdown_adds_up(db_session): ...
    # two suppliers, three products, two waste reasons, for each period key:
    # sum(bars) == total == sum(supplier spend); rows biggest first; sum(reasons) == wasted

def test_lists_stop_at_five(db_session): ...          # 7 products ordered and wasted -> 5 rows each, biggest first

@pytest.mark.parametrize("lead, days, on_time", [(3, 3, 1), (3, 4, 0), (0, 0, 1), (0, 1, 0)])
def test_on_time(db_session, lead, days, on_time): ...   # received `days` local days after it was sent

def test_supplier_spend_follows_the_order(db_session): ...
    # move the product to another supplier after the order: the spend stays with the order's supplier

def test_stock_value_counts_inactive_products(db_session): ...

def test_empty_shop(db_session): ...
    # summary: zeros and None shares; breakdown for each key: total 0, ticks [20, 10, 0], no rows, no peak

def test_free_goods_do_not_divide_by_zero(db_session): ...
    # an order at unit_cost 0.00: share == 0, height == 0, waste_share is None

@pytest.mark.parametrize("highest, top", [("0", 20), ("20", 20), ("21", 40), ("4766", 6000), ("8931", 10000), ("1234567", 2000000)])
def test_axis_top(highest, top): ...
```

- [ ] **Step 3: Run** `python -m pytest -p no:cacheprovider tests/test_periods.py tests/test_spending.py -q`. Expected: FAIL (modules missing).

- [ ] **Step 4: Implement `periods.py`.** `utc_bounds` ends at the start of the day after `last`.

- [ ] **Step 5: Implement `spending.py`.** One query loads the lines of the orders received in a span (`received_at`, `sent_at`, order id, the **order's** supplier and its lead time, product name and unit, quantity, the **line's** unit cost); another loads its waste movements. Group and add in Python: SQLite would add money as floats. Percentages round half up. On time: `local_day(received_at) <= local_day(sent_at) + lead_time_days`, the rule of `_expected_delivery` in `blueprints/orders/routes.py`. Ties sort by name.

- [ ] **Step 6: Run** the Step 3 command. Expected: PASS.

- [ ] **Step 7: Commit** `feat(restock): work out spend, waste and stock value`.

---

### Task 4: The Spending page and the Stock tile

**Files:**
- Create: `app/restock/blueprints/spending/__init__.py`, `routes.py`, `app/restock/templates/spending/index.html`, `tests/test_spending_page.py`
- Modify: `app/restock/__init__.py`, `app/restock/templates/_icons.html`, `app/restock/blueprints/stock/routes.py` (`index`), `app/restock/templates/stock/index.html`, `app/restock/static/css/app.css`, `tests/test_layout.py` (`PAGES` gains `/spending`)

**Interfaces:**
- Consumes: `summary`, `breakdown`, `month_spend`, `local_today`, `PERIODS` (Task 3).
- Produces: endpoint `spending.index` at `GET /spending`; `NAV` entry `("Spending", "spending.index", "spending")` after Orders; `data-tile` values `today`, `week`, `month`, `arriving`, `wasted`, `stock-value` on Spending and `spent-month` on Stock.

- [ ] **Step 1: Write the failing tests** in `tests/test_spending_page.py`. Fix the clock by patching `restock.blueprints.spending.routes.local_today` and `restock.blueprints.stock.routes.local_today` to return 2026-12-19:

```python
def test_spending_needs_login(client): ...                 # 302 to /login?next=%2Fspending

def test_tiles_and_sections(logged_in, db_session): ...
    # one received order today (10 x S$12.50), one sent (4 x S$12.50), waste of 2 "expired"
    # data-tile="today">S$125.00<   "1 order received"   data-tile="arriving">S$50.00<   "1 order sent"
    # data-tile="wasted">S$25.00<   "20.0% of spend"     "no spend last week"   "no spend last month"
    # headings: Where the money went, Spend over time, By supplier, Top products, Waste; "1 of 1"; "Expired"

@pytest.mark.parametrize("change, text", [(8, "+8% vs last week"), (-3, "\u22123% vs last week"),
                                          (0, "about the same as last week"), (None, "no spend last week")])
def test_change_wording(logged_in, monkeypatch, change, text): ...   # patch routes.summary

@pytest.mark.parametrize("key, bars", [("week", 7), ("month", 31), ("quarter", 13)])
def test_each_period(logged_in, db_session, key, bars): ...
    # 200; html.count('class="spend-col"') == bars; that period's link alone has aria-current="true"
    # the hidden table has the same number of body rows

@pytest.mark.parametrize("value", ["", "WEEK", "<script>alert(1)</script>"])
def test_unknown_period_shows_month(logged_in, db_session, value): ...
    # aria-current on "This month"; "alert(1)" not in the page

def test_empty_shop(logged_in, db_session): ...
    # 200 for every period; "Nothing was received in this period." and "No waste recorded in this period."

def test_names_are_escaped(logged_in, db_session): ...
    # product '<b>Beans & "Co"</b>', supplier "A & <i>B</i>": no "<b>Beans", no "<i>B"; "&lt;b&gt;Beans &amp;" present

def test_stock_page_links_to_spending(logged_in, db_session): ...
    # data-tile="spent-month">S$125.00< inside an <a href="/spending">; also 200 with no orders at all
```

- [ ] **Step 2: Run** `python -m pytest -p no:cacheprovider tests/test_spending_page.py tests/test_layout.py -q`. Expected: FAIL (404).

- [ ] **Step 3: Blueprint, nav and icon.** The route takes `key = request.args.get("period")`, falls back to `"month"` when it is not in `PERIODS`, and renders with `summary(today)` and `breakdown(key, today)`. Icon `spending`: `<path d="M3 21h18"/><path d="M6 21v-8M12 21V5M18 21v-11"/>`.

- [ ] **Step 4: Template**, following the mockup: six tiles (three per row), then the "Where the money went" heading with the period links as `.filter` links (`?period=week|month|quarter`, `aria-current="true"` on the current one), the chart card, the supplier table, and Top products beside Waste.
  - Sub-heading: `What restocking costs, counted on the day an order is marked received.`
  - Period line: `This month, 1 Dec to 19 Dec` (`This week, …`, `3 months, …`).
  - Tile notes: `1 order received` / `2 orders received`; `1 order sent`; `1.2% of spend`, or `—` without spend; `at today's unit cost`.
  - Headings use `h2`; the tables use `.table-card` and `.table-scroll`.

- [ ] **Step 5: Chart.** One flex column per bar, so the bars scale with the page and the text does not:

```html
<div class="spend-col" title="{{ bar.name }}: {{ bar.amount | money }}">
  <div class="spend-plot">
    {% if bar.peak %}<span class="spend-cap">{{ bar.amount | money }}</span>{% endif %}
    {% if bar.height %}<svg class="spend-bar" width="100%" height="{{ bar.height }}" aria-hidden="true"><rect width="100%" height="{{ bar.height + 4 }}" rx="4"/></svg>{% endif %}
  </div>
  <span class="spend-label">{{ bar.label }}</span>
</div>
```

  `.spend-plot` is a 180 px high flex column aligned to the bottom, so the cap sits on its bar. The `rect` is 4 px taller than its `svg`, which clips it, so only the top corners look round. Cap and label are zero-width centred boxes, so long text never widens a column. Grid lines and tick labels sit at 0, 90 and 180 px through fixed classes. Share bars: `<svg width="100%" height="6"><rect class="share-track" …/><rect class="share-fill" width="54%" …/></svg>`. After the chart comes a `visually-hidden` table (Day or Week, Spend) inside a wrapper with `position: relative; overflow: hidden`; without it a phone page scrolls sideways (the 2026-12-18 bug in `docs/changelog/bugfixes.md`).

- [ ] **Step 6: CSS** in `app.css`, existing tokens only: bars `--rr-accent`, at most 24 px wide, 2 px apart; waste bars `#B45309`; grid `--rr-line`; text in the normal and muted text colours, never a bar colour. `.tiles-3` (Spending) and `.tiles-5` (Stock), both two columns below 1200 px like `.tiles`.

- [ ] **Step 7: Stock tile.** `index()` passes `month_spend(local_today())`. The tile is an `<a class="tile tile-link" href="/spending">`: label `Spent this month`, the amount, note `See spending`.

- [ ] **Step 8: Run** `python -m pytest -p no:cacheprovider tests/test_spending_page.py tests/test_layout.py tests/test_stock_pages.py -q`. Expected: PASS.

- [ ] **Step 9: Look at it** in a browser: `MANAGER_PASSWORD=local-only flask --app wsgi run --port 8080` from `app/`, all three periods, at 1440 px and 375 px, with the console open. Expected: matches the mockup, no CSP error, nothing but tables scrolls sideways. (The figures stay empty until Task 5; receive one order first.)

- [ ] **Step 10: Commit** `feat(restock): Spending page and a spend tile on Stock`.

---

### Task 5: Sample history

**Files:**
- Create: `app/restock/services/sample_history.py`, `tests/test_sample_history.py`
- Modify: `app/restock/services/seed.py`, `tests/test_seed.py`, `tests/test_order_pages.py`

**Interfaces:**
- Consumes: `StockMovement` fields (Task 1), `local_today`, `summary`, `breakdown` (Task 3).
- Produces: `add_sample_history(today: date) -> None` (adds and flushes, does not commit); `seed_demo_data(today: date | None = None) -> bool` calls it after the products, with `local_today()` by default.

- [ ] **Step 1: Write the failing tests** in `tests/test_sample_history.py`, seeding with `TODAY = date(2026, 12, 19)`:

```python
def test_thirteen_weeks_of_received_orders(db_session): ...
    # 52 orders, all "received", created_by "system", 13 per supplier; created_at < sent_at < received_at
    # the newest received day is 18 Dec; nothing is dated 19 Dec; open_product_ids() == set(); no AuditEntry

def test_ledger_adds_up_to_the_starting_stock(db_session): ...
    # per product, ordered by (created_at, id): each stock_after == previous stock_after + change, never below 0,
    # the last one == product.stock, and product.stock == the value in seed.PRODUCTS
    # received movements match the order lines, product by product

def test_figures_look_like_a_cafe(db_session): ...
    # breakdown("quarter", TODAY): total / 13 between 7000 and 10000; waste_share between 1 and 3
    # all four reasons; at least one supplier with on_time < orders; summary(TODAY).today == 0

@pytest.mark.parametrize("today", [date(2026, 12, 14), date(2026, 12, 20), date(2027, 1, 1), date(2028, 3, 1)])
def test_works_on_any_day(db_session, today): ...     # the first two tests' rules hold for each

def test_same_history_every_time(db_session): ...
    # (day, SKU, change, reason) is identical after _clear_shop() and a second seed
```

- [ ] **Step 2: Change the tests that expected an empty shop** (§2): in `test_reset_restores_the_shop_and_keeps_audit`, replace the zero counts with "no order with a status in `OPEN_STATUSES`" and "the same number of orders, lines and movements as right after the first seed"; in `test_reset_needs_confirmation`, compare the movement count with the one taken right after seeding. No other existing test changes; if one fails, the history is wrong, not the test.

- [ ] **Step 3: Run** `python -m pytest -p no:cacheprovider tests/test_sample_history.py tests/test_seed.py tests/test_order_pages.py -q`. Expected: FAIL.

- [ ] **Step 4: Implement `add_sample_history`** with `random.Random(20261219)` and nothing else random. Times are Singapore times, stored as UTC. Go from the oldest week to the newest, so row ids follow the dates. For week `w` (0 is the newest) and supplier `s` in seed order:
  - received on `today - 1 - 7 * w - (0, 2, 4, 5)[s]` days at 09:30; sent `lead_time_days` earlier at 10:00, or two more days earlier for the late ones, `(s, w)` in `{(2, 1), (2, 6), (3, 4), (0, 9)}`; created five minutes before it was sent;
  - one line per product: `max(1, round(daily_sales * 7 * uniform(0.85, 1.15)))` at the product's unit cost;
  - each week, 7 of these 12 (product, most per entry, reason) are thrown away, 1 to the most each: `BRD-WHT-LOAF` 6 expired, `BRD-WHM-LOAF` 4 expired, `BKY-CRO-12` 2 expired, `BKY-TART-24` 2 damaged, `MLK-FRESH-2L` 5 expired, `CRM-WHIP-1L` 3 expired, `EGG-TRAY-30` 2 damaged, `MLK-OAT-1L` 3 spilled, `BKY-PAN-24` 2 expired, `CUP-ICE-16OZ` 2 damaged, `KB-ESP-1KG` 2 spilled, `SYR-GM-1L` 2 other;
  - the ledger for each line, actor `system`: `received` +q at 09:30 with the order number as its note; `waste` -w at 18:00, 1 to 5 days later but never after yesterday; `simulated_sale` -(q - w) at 20:00 six days later but never after yesterday, left out when it would be 0. Each cycle starts and ends at the product's starting stock, so `Product.stock` is never touched.

  If the waste share misses 1 to 3%, change the number of products thrown away each week, not the test.

- [ ] **Step 5: Run** the Step 3 command, then `tests/test_cli.py tests/test_stock_pages.py tests/test_app_factory.py`. Expected: PASS.

- [ ] **Step 6: Commit** `feat(restock): load the demo shop with 13 weeks of orders and waste`.

---

### Task 6: Guide, docs and final checks

**Files:**
- Modify: `app/restock/templates/help/index.html`, `tests/test_help.py`, `README.md`, `docs/changelog/changelog.md`

- [ ] **Step 1: Write the failing test:** in `test_help_names_real_buttons`, `/stock/change` must have `Waste (thrown away)` and `/spending` must have `Spending`, and the guide must name both in `<b>`. Run `tests/test_help.py`. Expected: FAIL.

- [ ] **Step 2: Guide.** In the walkthrough, after "Mark received": open **Spending** to see today's spend go up. Words: **Spend** (what received orders cost, at the order's prices), **Waste** (stock thrown away, at what it cost; never subtracted from spend), **Stock value** (stock times today's unit cost). Everyday tasks: **Record waste** (Stock, **Record stock change**, Kind **Waste (thrown away)**, with a reason) and **See what restocking costs**. Good to know: a wrong waste entry can be corrected in stock with an adjustment, but stays in the waste figure.

- [ ] **Step 3: README.** The pages table (Spending, Record stock change, the fifth Stock tile); the demo script (one step after "Mark received"); a short "Sample history" note: press **Reset demo data** once after this deploy, and before a demo when the last reset was days ago; "Stock only changes through the ledger" gains waste; going back to an image from before this change needs `flask --app wsgi db downgrade 0001_initial` run with the new image first.

- [ ] **Step 4: Changelog**, under Unreleased, Added: one `restock` entry in the file's form (**Why**, **Behavior**, **Constraints**) covering the page, waste, migration `0002_waste`, the sample history, the reset and the rollback note.

- [ ] **Step 5: Full suite on SQLite**, as two halves at the same time. Expected: all pass, 2 skipped (the PostgreSQL-only tests).

- [ ] **Step 6: Full suite on PostgreSQL 17** with `TEST_DATABASE_URL` pointing at an empty throwaway database. Expected: 0 failed, 0 skipped. Docker Desktop was not running on 2026-12-19; ask the owner to start it rather than starting it yourself. If it cannot be run, say so in the pull request; do not claim it.

- [ ] **Step 7: Walk the 2-minute demo** in a browser on the seeded app, including Spending before and after **Mark received** (today goes from S$0.00 to the order's total) and one waste entry.

- [ ] **Step 8: Commit** `docs(restock): Spending and waste in the guide, README and changelog`. Then use superpowers:finishing-a-development-branch. The pull request has Summary, Validation and Impact, and names the migration, the reset to press in UAT and PRD, and the rollback step.

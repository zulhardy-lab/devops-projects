# Design: RestockR, spending and waste (`apps/restock/`)

Date: 2026-12-19. Status: **approved** (2026-12-19, migration included). Size: project (a new page, a new kind of stock change,
a database migration, sample history).

Mockup: [RestockR spending and waste mockup](https://claude.ai/artifact/UMzPQUoF5NEqNfhHJZ7cSF) (private to the owner). This
document is the source of truth where the two differ.

## 1. Intent

RestockR drafts, sends and receives orders, but cannot answer "how much did we spend on restocking today, this week,
this month?". Every order's total and dates are stored; nothing adds them up. Waste is not visible at all: stock
thrown away is an adjustment with a free-text note.

The owner asked for spending totals, and for a comparison with leading inventory software (MarketMan, Zoho Inventory,
Square, inFlow, Cin7, Lightspeed). Spend by period, supplier and product, stock value, and waste were the gaps worth
closing. The owner approved the Spending page and asked to **include waste too** (2026-12-19).

Why (our reading, not stated by the owner): the app is shown to interviewers, and these are the first questions a
real café manager would ask.

### Goals

- A **Spending** page: totals for today, this week and this month, with a comparison; spend over time, by supplier
  and by product; on-time deliveries; stock value; waste.
- **Waste** can be recorded with a reason, and is valued at what the goods cost at that time.
- The Stock page shows this month's spend and links to the new page.
- The demo shop comes with about three months of history, so the page is full from the start.

### Non-goals

- Sales revenue, profit, recipes, or "expected against actual" usage: the app has no selling prices or recipes.
- Price-change reports, slow-moving stock, budgets, alerts, CSV or PDF export, custom date ranges.
- Invoices, and paid prices that differ from the order. Spend uses the order's own prices.
- An undo for waste. Like a sale, a wrong entry stays in the ledger; an adjustment corrects the stock, not the waste
  figure.
- Turning old adjustments ("Spilled") into waste.

### Anti-goals (a failure even if it works)

- Totals that disagree with the orders they come from.
- A past figure that changes because today's unit cost was edited.
- Sample history that leaves an order open, changes the starting stock, or breaks the 2-minute demo.
- Loosening the Content-Security-Policy, or adding JavaScript.

## 2. Constraints found in the code

- **CSP** `default-src 'self'`: no inline styles or scripts. The chart is inline SVG drawn on the server, sized with
  SVG attributes and coloured by classes in `app.css`.
- **Times** are stored in UTC and shown in Singapore time. Days, weeks and months are Singapore ones; SQLite hands
  back naive datetimes, which are UTC.
- **`stock_movements.reason`** has a check constraint listing the allowed reasons, so waste needs a migration. It is
  the app's first since `0001_initial`. `docs/agent-rules/repository-rules.md` requires the owner's approval for a
  migration: **approving this design is that approval.**
- **Rolling update:** the init container migrates while old pods still serve, so new columns must be nullable and old
  code must keep working. After the migration, rolling back to the previous image needs a database downgrade first:
  that image's init step does not know revision `0002`.
- **Stock only changes through the ledger**, under the product row lock (`lock_products`, then `apply_change`).
- The demo tuning in `services/seed.py` (exactly three products certain to be low after one simulated day) must hold.
- `test_seed.py` and `test_reset_needs_confirmation` in `test_order_pages.py` expect no orders or no movements after a
  reset. That changes on purpose: it becomes "no open orders, and the sample history is back".

## 3. Approaches

**Where the figures go**

| | Approach | Trade-off |
|---|---|---|
| **A (picked by the owner)** | A Spending page, plus one tile on Stock | Room to show where the money went; one more item in the sidebar |
| B | Only more tiles on Stock | Smallest, but the page is already full and tiles cannot show suppliers or products |
| C | CSV export, analysed in a spreadsheet | Brings back the manual work the app is meant to remove |

**How waste is stored** (our pick, approved with this design)

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | A `waste` stock movement with a waste reason and the unit cost at that time | One migration; past waste keeps its value when prices change; one ledger for all stock |
| B | Use adjustments and search their notes | No migration, but "spilled", "Spilt" and "dropped" never add up |
| C | A separate waste table | Clean reports, but two places that explain one stock change |

## 4. What gets built

### Recording waste (Stock, then **Record stock change**)

- Kind gets a third choice: **Waste (thrown away)**, next to Sale and Adjustment.
- A new field, **Waste reason**: Expired, Damaged, Spilled or made wrong, Other. It is always visible (no
  JavaScript), with the help text "Only for waste".
- Quantity is a positive number, at least 1, and cannot exceed the stock. The note is optional.
- Waste without a reason is refused. So is a reason with a sale or an adjustment, because it probably means the
  wrong kind was picked.
- It takes stock out under the same lock as a sale, and writes the audit entry `stock.wasted`. A product that falls
  to its reorder point is picked up by the next check as usual.

### Data

Migration `0002`, on `stock_movements`:

- `reason` also allows `waste`;
- `waste_reason`, nullable: `expired`, `damaged`, `spilled`, `other`;
- `unit_cost`, nullable `Numeric(10, 2)`: the product's unit cost when the waste was recorded;
- a check constraint: a waste row has both new values and a negative change; any other row has neither value.

The downgrade turns waste rows into adjustments, with the waste reason added to the note (cut at 200 characters),
then drops the columns and restores the old constraint.

### The Spending page (`/spending`, sidebar label "Spending", after Orders)

```
Spending

Today          This week         This month
S$0.00         S$4,210.00        S$21,870.00
               +8% vs last week  -3% vs last month

Still to arrive   Wasted this month    Stock value
S$640.00          S$412.00             S$5,200.00
2 orders sent     1.9% of spend        at today's unit cost

Where the money went                            [ This week | This month | 3 months ]

Spend over time    (bars)
By supplier        supplier | spend | share | orders | on time
Top products       product | quantity | spend
Waste              by reason: value | most wasted: product | quantity | value
```

(Figures are made up.)

**Rules for the figures**

- **Spend** is the sum of quantity x order price over orders with status `received`, on the day they were received.
- **Still to arrive** is the total of orders with status `sent`. Drafts, failed and rejected orders count nowhere.
- **Weeks** start on Monday.
- **Comparisons** cover the same number of days: Monday to today against Monday to the same weekday last week; the 1st
  to today against the 1st to the same date last month, or that month's last day if it is shorter. If the earlier
  period had no spend, the tile says "no spend by this day last week" (or month) and shows no percentage. A change that rounds to
  0% reads "about the same".
- **Waste** is the sum of quantity x the stored unit cost of `waste` movements. The percentage divides it by the spend
  of the same period, and shows a dash when there was none. Waste is shown next to spend and never subtracted from
  it: the goods were already paid for.
- **Stock value** is stock x today's unit cost over all products, inactive ones included, because they are still on
  the shelf.
- **On time** means received on or before the sent date plus the supplier's lead time, the same date the order page
  shows as expected. Shown as "11 of 13". It uses the supplier's current lead time.

**Period buttons** are plain links (`?period=week|month|quarter`); anything else shows the month. They change the
chart and the three sections under it. The six tiles stay the same.

- This week: 7 daily bars, Monday to Sunday.
- This month: one bar per day of the month.
- 3 months: 13 weekly bars, this week and the 12 before it.

**Lists:** suppliers and waste reasons are shown in full, biggest first; top products and most wasted products show
the first 5. Each section has its own "nothing yet" text.

**Chart:** each bar has its date and amount as a tooltip, and a visually hidden table gives screen readers the same
numbers.

### Stock page

One more tile, **Spent this month**, linking to the Spending page.

### Sample history

Loaded with the demo shop: on an empty database, and by **Reset demo data**.

- 13 weeks, one received order per supplier per week, ending **yesterday**. Today's spend starts at S$0.00, so
  **Mark received** visibly moves it during a demo.
- Quantities are about a week of each product's usual daily sales, give or take 15%, at the product's unit cost. That
  comes to roughly S$8,000 a week.
- A few deliveries are late, so on-time is not always perfect.
- Waste is about 2% of spend, mostly bread, pastries and dairy, with all four reasons.
- The random seed is fixed, so every reset gives the same history relative to the day it is pressed.
- The ledger adds up. For each delivery it holds the goods received, any waste, and one sales movement for the rest,
  so every product ends at exactly its current starting stock.
- The orders are marked `created_by = system`, carry no email text, and have no audit entries of their own.

A shop that already has products is never touched by an update. After the deploy, the owner presses **Reset demo data**
once in UAT and once in PRD. The history does not move with time, so it is worth a reset before a demo when the last
one was more than a few days ago.

### Elsewhere

- The guide: what Spending shows, the words "spend", "waste" and "stock value", and how to record waste.
- README: the new page, waste, sample history, migration, one step in the 2-minute demo.
- `docs/changelog/changelog.md`: an "Added" entry.

## 5. Tests (test-first per task)

- **Periods:** an order received at 23:30 and one at 00:30 Singapore time fall on different days; Monday and Sunday;
  the 31st against a shorter month; January against December.
- **Spend:** only received orders count; changing a product's unit cost changes neither past spend nor past waste;
  supplier and product totals add up to the period total; no division by zero with no data.
- **On time:** on the expected day, one day late, and a lead time of 0.
- **Waste:** a reason is needed for waste and refused otherwise; not below zero; the cost is stored; the audit entry;
  the next check drafts an order for it.
- **Migration:** existing rows survive the upgrade; the constraints hold; the downgrade keeps waste as adjustments.
- **Sample history:** no open orders; nothing dated today; starting stock unchanged; the ledger adds up and never
  goes below zero; the existing demo tuning tests still pass.
- **Page:** needs the login; every period works; an empty shop works; no inline styles or scripts.
- The unit suite also runs on PostgreSQL once before the pull request, because the migration changes a constraint
  there.

## 6. Left to the builder

File layout, the exact chart look within the existing colours, the wording of empty states, and which sample
deliveries are late.

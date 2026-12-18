"""Stock changes: sales, adjustments, waste, simulated sales and CSV import.

Nothing here commits; the caller commits so a change and its audit entry land together."""
import csv
import io
import random
from dataclasses import dataclass

from sqlalchemy import select

from restock.extensions import db
from restock.models import PoLine, Product, PurchaseOrder, StockMovement
from restock.models._types import OPEN_STATUSES, WASTE_REASONS
from restock.services.audit import record

MAX_CSV_BYTES = 1_000_000
MAX_CSV_ROWS = 1000
MAX_STOCK = 100_000
STOCK_PROBLEM = "stock must be a whole number 0\u2013100000"


class StockError(ValueError):
    pass


class CsvImportError(ValueError):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass
class ImportResult:
    changed: int
    unchanged: int


def lock_products(ids) -> dict[int, Product]:
    """Locks the products' rows, in id order so two writers never wait on each other in a circle, and re-reads
    them so the stock is the committed value, not one already loaded in the session. Every stock write takes
    this lock first. FOR NO KEY UPDATE still lets other transactions insert rows that point at the product.
    SQLite (one worker) ignores the clause."""
    ids = sorted(set(ids))
    if not ids:
        return {}
    query = (
        select(Product).where(Product.id.in_(ids)).order_by(Product.id)
        .with_for_update(key_share=True).execution_options(populate_existing=True)
    )
    return {product.id: product for product in db.session.scalars(query)}


def apply_change(product: Product, change: int, reason: str, actor: str, note: str | None = None) -> StockMovement:
    new_stock = product.stock + change
    if new_stock < 0:
        raise StockError(f"Only {product.stock} of {product.sku} in stock.")
    product.stock = new_stock
    movement = StockMovement(product=product, change=change, stock_after=new_stock, reason=reason, note=note, actor=actor)
    db.session.add(movement)
    return movement


def record_sale(product: Product, quantity: int, actor: str = "manager") -> StockMovement:
    if quantity < 1:
        raise StockError("Quantity must be at least 1.")
    return apply_change(product, -quantity, "sale", actor)


def adjust(product: Product, change: int, note: str, actor: str = "manager") -> StockMovement:
    note = (note or "").strip()
    if change == 0:
        raise StockError("The change cannot be zero.")
    if not note:
        raise StockError("A note is required for an adjustment.")
    return apply_change(product, change, "adjustment", actor, note)


def record_waste(product: Product, quantity: int, waste_reason: str, note: str | None = None,
                 actor: str = "manager") -> StockMovement:
    if quantity < 1:
        raise StockError("Quantity must be at least 1.")
    if waste_reason not in WASTE_REASONS:
        raise StockError("Choose a waste reason.")
    movement = apply_change(product, -quantity, "waste", actor, (note or "").strip() or None)
    movement.waste_reason = waste_reason
    movement.unit_cost = product.unit_cost
    return movement


def simulate_day(rng: random.Random, actor: str = "manager") -> list[StockMovement]:
    movements = []
    for product in lock_products(db.session.scalars(select(Product.id).where(Product.active))).values():
        if not product.active:  # deactivated while we waited for the lock
            continue
        quantity = min(product.stock, round(product.daily_sales * rng.uniform(0.5, 1.5)))
        if quantity > 0:
            movements.append(apply_change(product, -quantity, "simulated_sale", actor))
    record(actor, "demo.simulated_sales", details=f"{len(movements)} products sold")
    return movements


def _parse_csv(data: bytes) -> list[tuple[int, str, str]]:
    """Returns (line number, sku, stock text) per data row, or raises CsvImportError."""
    if len(data) > MAX_CSV_BYTES:
        raise CsvImportError(["The file is larger than 1 MB."])
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise CsvImportError(["The file is not UTF-8 text."]) from None
    reader = csv.reader(io.StringIO(text, newline=""))
    header = next(reader, None)
    if header is None or [cell.strip().lower() for cell in header] != ["sku", "stock"]:
        raise CsvImportError(["The first line must be the header: sku,stock"])
    rows, problems = [], []
    try:
        for row in reader:
            if not any(cell.strip() for cell in row):
                continue
            if len(rows) >= MAX_CSV_ROWS:
                raise CsvImportError([f"The file has more than {MAX_CSV_ROWS} rows."])
            if len(row) != 2:
                problems.append(f"line {reader.line_num}: expected two columns, sku and stock")
                continue
            rows.append((reader.line_num, row[0].strip(), row[1].strip()))
    except csv.Error:
        raise CsvImportError(["The file is not a valid CSV."]) from None
    if problems:
        raise CsvImportError(problems)
    return rows


def import_stock_csv(data: bytes, actor: str = "manager") -> ImportResult:
    rows = _parse_csv(data)
    products = {
        p.sku: p for p in db.session.scalars(select(Product).where(Product.sku.in_({sku for _, sku, _ in rows})))
    }
    problems, seen, targets = [], set(), []
    for line, sku, text in rows:
        if sku in seen:
            problems.append(f"line {line}: SKU '{sku}' appears twice")
            continue
        seen.add(sku)
        if sku not in products:
            problems.append(f"line {line}: unknown SKU '{sku}'")
            continue
        if not (len(text) <= 6 and text.isascii() and text.isdigit() and int(text) <= MAX_STOCK):
            problems.append(f"line {line}: {STOCK_PROBLEM}")
            continue
        targets.append((products[sku], int(text)))
    if problems:
        raise CsvImportError(problems)
    lock_products(product.id for product, _ in targets)  # re-reads each product's stock under the lock
    changed = 0
    for product, new_stock in targets:
        if new_stock != product.stock:
            apply_change(product, new_stock - product.stock, "import", actor)
            changed += 1
    unchanged = len(targets) - changed
    record(actor, "stock.imported", details=f"{changed} changed, {unchanged} unchanged")
    return ImportResult(changed=changed, unchanged=unchanged)


def open_product_ids() -> set[int]:
    query = select(PoLine.product_id).join(PurchaseOrder).where(PurchaseOrder.status.in_(OPEN_STATUSES))
    return set(db.session.scalars(query))


def product_status(product: Product, on_open_order: bool) -> str:
    if on_open_order:
        return "ordered"
    return "low" if product.stock <= product.reorder_point else "ok"


def days_left(product: Product) -> float | None:
    if product.daily_sales == 0:
        return None
    return product.stock / product.daily_sales


# The stock page. A row is (product, status, days_left), status one of ok, low, ordered, inactive.
STOCK_FILTERS = ("low", "ordered", "ok")


def sort_stock_rows(rows: list) -> list:
    """Active products by days left, soonest first (no daily sales after them, by name); inactive ones last, by name."""
    active = [r for r in rows if r[1] != "inactive"]
    inactive = [r for r in rows if r[1] == "inactive"]
    active.sort(key=lambda r: (r[2] is None, r[2] or 0, r[0].name.casefold()))
    inactive.sort(key=lambda r: r[0].name.casefold())
    return active + inactive


def filter_stock_rows(rows: list, show: str | None) -> list:
    """Only the rows with that status when `show` is one of STOCK_FILTERS; every row otherwise."""
    if show in STOCK_FILTERS:
        return [r for r in rows if r[1] == show]
    return list(rows)


def count_by_status(rows: list) -> dict[str, int]:
    counts = {"all": len(rows), **{name: 0 for name in STOCK_FILTERS}}
    for _, status, _ in rows:
        if status in STOCK_FILTERS:
            counts[status] += 1
    return counts

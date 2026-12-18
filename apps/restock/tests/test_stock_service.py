import random

import pytest
from helpers import make_product, make_supplier
from sqlalchemy import select, text

from restock.extensions import db

from restock.models import AuditEntry, PoLine, Product, PurchaseOrder, StockMovement
from restock.services import stock
from restock.services.stock import CsvImportError, StockError


def movements(session):
    return session.scalars(select(StockMovement).order_by(StockMovement.id)).all()


def test_sale_lowers_stock_and_records_movement(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10)
    movement = stock.record_sale(product, 3)
    assert product.stock == 7
    assert (movement.change, movement.stock_after, movement.reason, movement.actor) == (-3, 7, "sale", "manager")


def test_sale_below_zero_refused(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=2)
    with pytest.raises(StockError):
        stock.record_sale(product, 3)
    assert product.stock == 2
    assert movements(db_session) == []


def test_sale_quantity_must_be_positive(db_session):
    product = make_product(db_session, make_supplier(db_session))
    for bad in (0, -1):
        with pytest.raises(StockError):
            stock.record_sale(product, bad)


def test_adjust_needs_note(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10)
    for note in ("", "   "):
        with pytest.raises(StockError):
            stock.adjust(product, 5, note)
    with pytest.raises(StockError):
        stock.adjust(product, 0, "recount")
    movement = stock.adjust(product, -4, "damaged")
    assert (product.stock, movement.reason, movement.note) == (6, "adjustment", "damaged")


def test_simulate_day_never_below_zero(db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=3, daily_sales=50)
    make_product(db_session, supplier, sku="OFF", stock=9, daily_sales=5, active=False)
    for seed in range(10):
        product.stock = 3
        stock.simulate_day(random.Random(seed))
        assert product.stock >= 0
    db_session.commit()
    assert db_session.scalar(select(Product.stock).where(Product.sku == "OFF")) == 9


def test_simulate_day_records_movements_and_audit(db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="A", stock=100, daily_sales=10)
    make_product(db_session, supplier, sku="B", stock=100, daily_sales=0)
    made = stock.simulate_day(random.Random(1))
    assert len(made) == 1 and made[0].reason == "simulated_sale" and made[0].change < 0
    entry = db_session.scalars(select(AuditEntry).where(AuditEntry.action == "demo.simulated_sales")).one()
    assert "1" in entry.details


def test_import_sets_counts_and_records_difference(db_session):
    supplier = make_supplier(db_session)
    a = make_product(db_session, supplier, sku="A", stock=2)
    b = make_product(db_session, supplier, sku="B", stock=9)
    result = stock.import_stock_csv(b"sku,stock\nA,5\nB,9\n")
    assert (result.changed, result.unchanged) == (1, 1)
    assert (a.stock, b.stock) == (5, 9)
    (movement,) = movements(db_session)
    assert (movement.change, movement.stock_after, movement.reason) == (3, 5, "import")
    assert db_session.scalars(select(AuditEntry).where(AuditEntry.action == "stock.imported")).one()


def test_import_is_all_or_nothing(db_session):
    a = make_product(db_session, make_supplier(db_session), sku="A", stock=2)
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(b"sku,stock\nA,5\nXX-1,3\n")
    assert err.value.problems == ["line 3: unknown SKU 'XX-1'"]
    assert a.stock == 2
    assert movements(db_session) == []


def test_import_accepts_excel_csv(db_session):
    a = make_product(db_session, make_supplier(db_session), sku="A", stock=2)
    result = stock.import_stock_csv(b"\xef\xbb\xbfSKU , Stock\r\nA , 5\r\n\r\n")
    assert result.changed == 1 and a.stock == 5


def test_import_rejects_duplicates_bad_numbers_and_big_files(db_session):
    supplier = make_supplier(db_session)
    for sku in ("A", "B", "C", "D", "E"):
        make_product(db_session, supplier, sku=sku, stock=1)
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(b"sku,stock\nA,1\nA,2\nB,-1\nC,2.5\nD,abc\nE,100001\n")
    assert err.value.problems == [
        "line 3: SKU 'A' appears twice",
        "line 4: stock must be a whole number 0\u2013100000",
        "line 5: stock must be a whole number 0\u2013100000",
        "line 6: stock must be a whole number 0\u2013100000",
        "line 7: stock must be a whole number 0\u2013100000",
    ]
    with pytest.raises(CsvImportError):
        stock.import_stock_csv(b"name,qty\nA,1\n")
    with pytest.raises(CsvImportError):
        stock.import_stock_csv(b"\xff\xfe\x00bad")


def test_product_status_and_days_left(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10, reorder_point=5, daily_sales=4)
    assert stock.product_status(product, False) == "ok"
    assert stock.product_status(product, True) == "ordered"
    product.stock = 5
    assert stock.product_status(product, False) == "low"
    assert stock.product_status(product, True) == "ordered"
    assert stock.days_left(product) == 1.25
    product.daily_sales = 0
    assert stock.days_left(product) is None


def test_open_product_ids(db_session):
    supplier = make_supplier(db_session)
    ids = {}
    for status in ("draft", "sent", "send_failed", "rejected", "received"):
        product = make_product(db_session, supplier, sku=status)
        order = PurchaseOrder(supplier_id=supplier.id, status=status, created_by="system")
        order.lines.append(PoLine(product_id=product.id, quantity=1, unit_cost=product.unit_cost))
        db_session.add(order)
        ids[status] = product.id
    db_session.flush()
    assert stock.open_product_ids() == {ids["draft"], ids["sent"], ids["send_failed"]}


def make_many(session, count):
    supplier = make_supplier(session)
    session.add_all(
        Product(sku=f"S{i}", name=f"P{i}", unit="each", stock=0, reorder_point=0, reorder_qty=1,
                unit_cost=1, daily_sales=0, supplier=supplier)
        for i in range(count)
    )
    session.flush()


def csv_of(count):
    return b"sku,stock\n" + b"".join(f"S{i},1\n".encode() for i in range(count))


def test_import_row_limit(db_session):
    make_many(db_session, 1001)
    assert stock.import_stock_csv(csv_of(1000)).changed == 1000
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(csv_of(1001))
    assert err.value.problems == ["The file has more than 1000 rows."]


def test_import_size_limit(db_session):
    make_many(db_session, 1)
    assert stock.import_stock_csv(b"sku,stock\nS0,1\n" + b"\n" * 900_000).changed == 1
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(b"sku,stock\nS0,1\n" + b"\n" * 1_000_000)
    assert err.value.problems == ["The file is larger than 1 MB."]


def test_import_huge_number_is_a_normal_problem(db_session):
    make_many(db_session, 1)
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(b"sku,stock\nS0," + b"9" * 5000 + b"\n")
    assert err.value.problems == ["line 2: stock must be a whole number 0\u2013100000"]


def test_import_oversized_field_is_a_csv_error(db_session):
    make_many(db_session, 1)
    with pytest.raises(CsvImportError) as err:
        stock.import_stock_csv(b"sku,stock\nS0," + b"1" * 200_000 + b"\n")
    assert err.value.problems == ["The file is not a valid CSV."]


def _set_stock_behind_the_session(product_id, value):
    """Another pod's commit: the session still holds the old value."""
    with db.engine.begin() as connection:
        connection.execute(text("UPDATE products SET stock = :s WHERE id = :id"), {"s": value, "id": product_id})


def test_lock_products_in_id_order_and_refreshed(db_session):
    supplier = make_supplier(db_session)
    made = [make_product(db_session, supplier, sku=sku, stock=10) for sku in ("C", "A", "B")]
    db_session.commit()
    assert made[1].stock == 10  # loaded, about to go stale
    _set_stock_behind_the_session(made[1].id, 42)
    locked = stock.lock_products([made[2].id, made[0].id, made[1].id, made[0].id])
    assert list(locked) == sorted(p.id for p in made)
    assert locked[made[1].id] is made[1] and made[1].stock == 42
    assert stock.lock_products([]) == {}


def test_simulate_day_uses_the_current_stock(db_session):
    product = make_product(db_session, make_supplier(db_session), stock=10, daily_sales=2)
    db_session.commit()
    _set_stock_behind_the_session(product.id, 50)
    made = stock.simulate_day(random.Random(1))
    assert made[0].stock_after == 50 + made[0].change == product.stock


def test_import_uses_the_current_stock(db_session):
    product = make_product(db_session, make_supplier(db_session), sku="A", stock=10)
    db_session.commit()
    _set_stock_behind_the_session(product.id, 30)
    stock.import_stock_csv(b"sku,stock\nA,25\n")
    assert [(m.change, m.stock_after) for m in movements(db_session)] == [(-5, 25)]


def _row(name, status, left):
    from types import SimpleNamespace
    return (SimpleNamespace(name=name), status, left)


def test_sort_stock_rows_by_days_left_then_no_sales_then_inactive():
    rows = [_row("Zed", "inactive", None), _row("Beta", "ok", 5.0), _row("alpha", "ok", None),
            _row("Gamma", "low", 1.0), _row("Abe", "inactive", None)]
    names = [r[0].name for r in stock.sort_stock_rows(rows)]
    assert names == ["Gamma", "Beta", "alpha", "Abe", "Zed"]


def test_filter_and_count_stock_rows():
    rows = [_row("A", "low", 1.0), _row("B", "ordered", 2.0), _row("C", "ok", 9.0), _row("D", "inactive", None)]
    assert [r[0].name for r in stock.filter_stock_rows(rows, "low")] == ["A"]
    assert [r[0].name for r in stock.filter_stock_rows(rows, "ordered")] == ["B"]
    assert [r[0].name for r in stock.filter_stock_rows(rows, "ok")] == ["C"]
    for junk in (None, "", "LOW", "inactive", "<script>"):
        assert len(stock.filter_stock_rows(rows, junk)) == 4
    assert stock.count_by_status(rows) == {"all": 4, "low": 1, "ordered": 1, "ok": 1}
    assert stock.STOCK_FILTERS == ("low", "ordered", "ok")

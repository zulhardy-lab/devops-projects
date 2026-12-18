import re
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from restock.extensions import db
from restock.models import AuditEntry, Product, StockMovement, Supplier
from restock.services.seed import seed_demo_data
from tests.helpers import make_draft, make_product, make_supplier


def _shop(session):
    seed_demo_data()
    session.commit()


def _audit(session):
    return [e.action for e in session.scalars(select(AuditEntry).order_by(AuditEntry.id))]


def _product_form(supplier_id, **overrides):
    data = dict(sku="NEW-1", name="New thing", unit="box", stock="5", reorder_point="2", reorder_qty="10",
                unit_cost="3.50", daily_sales="1", supplier_id=str(supplier_id), active="y")
    data.update(overrides)
    return data


def test_stock_page_lists_products_with_status(logged_in, db_session):
    _shop(db_session)
    active = db_session.scalar(select(func.count()).select_from(Product).where(Product.active))
    response = logged_in.get("/")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "S$" in html
    assert html.count('data-sku="') == active
    assert "OK" in html


def test_stock_page_shows_ordered_and_waiting_banner(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=1, reorder_point=5)
    make_draft(db_session, supplier, [(product, 20)])
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    assert "Ordered" in html
    assert "1 order waiting for approval" in html


def test_days_left_shows_dash_for_zero_sales(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, stock=10, daily_sales=0)
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    assert 'data-days-left="—"' in html


def test_create_and_edit_product(logged_in, db_session):
    supplier = make_supplier(db_session)
    db_session.commit()
    response = logged_in.post("/products/new", data=_product_form(supplier.id))
    assert response.status_code == 302
    product = db_session.scalar(select(Product).where(Product.sku == "NEW-1"))
    assert product.stock == 5 and product.unit_cost == Decimal("3.50")
    assert "New thing" in logged_in.get("/").get_data(as_text=True)
    response = logged_in.post(f"/products/{product.id}/edit", data=_product_form(supplier.id, reorder_point="4"))
    assert response.status_code == 302
    db_session.expire_all()
    assert db_session.get(Product, product.id).reorder_point == 4
    assert "product.created" in _audit(db_session) and "product.updated" in _audit(db_session)


def test_duplicate_sku_is_a_form_error(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="DUP-1")
    db_session.commit()
    response = logged_in.post("/products/new", data=_product_form(supplier.id, sku="DUP-1"))
    assert response.status_code == 200
    assert "already used" in response.get_data(as_text=True)
    assert db_session.scalar(select(func.count()).select_from(Product)) == 1


@pytest.mark.parametrize("field", ["stock", "reorder_qty", "reorder_point", "daily_sales"])
@pytest.mark.parametrize("bad", ["", "-5", "2.5", "abc", "99999999999"])
def test_number_fields_reject_bad_input(logged_in, db_session, field, bad):
    supplier = make_supplier(db_session)
    db_session.commit()
    response = logged_in.post("/products/new", data=_product_form(supplier.id, **{field: bad}))
    assert response.status_code == 200
    assert "is-invalid" in response.get_data(as_text=True)
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_reorder_qty_must_be_at_least_one(logged_in, db_session):
    supplier = make_supplier(db_session)
    db_session.commit()
    response = logged_in.post("/products/new", data=_product_form(supplier.id, reorder_qty="0"))
    assert response.status_code == 200
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_unit_cost_rejects_bad_input(logged_in, db_session):
    supplier = make_supplier(db_session)
    db_session.commit()
    for bad in ["", "-1", "abc", "100000"]:
        response = logged_in.post("/products/new", data=_product_form(supplier.id, unit_cost=bad))
        assert response.status_code == 200
    assert db_session.scalar(select(func.count()).select_from(Product)) == 0


def test_record_sale_and_adjustment(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=10)
    db_session.commit()
    response = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "sale", "quantity": "2"})
    assert response.status_code == 302
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 8
    response = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "adjustment", "quantity": "-1", "note": ""})
    assert response.status_code == 200
    assert "note" in response.get_data(as_text=True).lower()
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 8
    response = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "adjustment", "quantity": "-1", "note": "Spilled"})
    assert response.status_code == 302
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 7


def test_sale_more_than_stock_is_a_form_error(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=1)
    db_session.commit()
    response = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "sale", "quantity": "5"})
    assert response.status_code == 200
    assert "Only 1" in response.get_data(as_text=True)


@pytest.mark.parametrize("quantity", ["0", "-2"])
def test_sale_below_one_is_a_form_error(logged_in, db_session, quantity):
    product = make_product(db_session, make_supplier(db_session), stock=10)
    db_session.commit()
    response = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "sale", "quantity": quantity})
    assert response.status_code == 200
    assert "A sale must be at least 1." in response.get_data(as_text=True)
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 10


def test_import_page_reports_problems(logged_in, db_session):
    supplier = make_supplier(db_session)
    for sku in ("A", "B", "C"):
        make_product(db_session, supplier, sku=sku, stock=10)
    db_session.commit()
    import io

    bad = logged_in.post("/stock/import", data={"file": (io.BytesIO(b"sku,stock\nA,1\nZZZ,2\n"), "c.csv")},
                         content_type="multipart/form-data")
    assert bad.status_code == 200
    assert "unknown SKU" in bad.get_data(as_text=True)
    good = logged_in.post("/stock/import", data={"file": (io.BytesIO(b"sku,stock\nA,1\nB,2\nC,3\n"), "c.csv")},
                          content_type="multipart/form-data", follow_redirects=True)
    assert "3 changed" in good.get_data(as_text=True)


def test_supplier_create_and_edit(logged_in, db_session):
    response = logged_in.post("/suppliers/new", data={"name": "  Fresh Co ", "email": " hi@fresh.example ", "lead_time_days": "2"})
    assert response.status_code == 302
    supplier = db_session.scalar(select(Supplier).where(Supplier.name == "Fresh Co"))
    assert supplier.email == "hi@fresh.example"
    assert "Fresh Co" in logged_in.get("/suppliers").get_data(as_text=True)
    response = logged_in.post(f"/suppliers/{supplier.id}/edit", data={"name": "Fresh Co", "email": "new@fresh.example", "lead_time_days": "4"})
    assert response.status_code == 302
    db_session.expire_all()
    assert db_session.get(Supplier, supplier.id).lead_time_days == 4
    assert "supplier.created" in _audit(db_session) and "supplier.updated" in _audit(db_session)


@pytest.mark.parametrize("email", ["a@b.example\nBcc: x@y.example", "a b@c.example", "nobody", "a@b", "a@b.example\r\n"])
def test_supplier_email_rejects_whitespace_and_junk(logged_in, db_session, email):
    response = logged_in.post("/suppliers/new", data={"name": "X", "email": email, "lead_time_days": "2"})
    if email.endswith("\r\n"):
        assert response.status_code == 302  # surrounding whitespace is stripped
        return
    assert response.status_code == 200
    assert db_session.scalar(select(func.count()).select_from(Supplier)) == 0


def test_supplier_duplicate_name_is_a_form_error(logged_in, db_session):
    make_supplier(db_session, name="Dup")
    db_session.commit()
    response = logged_in.post("/suppliers/new", data={"name": "Dup", "email": "a@b.example", "lead_time_days": "1"})
    assert response.status_code == 200


def test_times_shown_in_singapore(app):
    localtime = app.jinja_env.filters["localtime"]
    assert localtime(datetime(2026, 12, 12, 6, 5, tzinfo=timezone.utc)) == "12 Dec 2026, 14:05"
    assert localtime(datetime(2026, 12, 2, 6, 5)) == "2 Dec 2026, 14:05"  # naive means UTC
    assert localtime("2026-12-12T06:05:00+00:00") == "12 Dec 2026, 14:05"
    assert localtime(None) == "—"


def test_money_filter(app):
    assert app.jinja_env.filters["money"](Decimal("1234.5")) == "S$1,234.50"


def test_pages_need_login(client):
    for path in ("/products/new", "/stock/change", "/stock/import", "/suppliers", "/suppliers/new"):
        assert client.get(path).status_code == 302


def test_nav_lists_existing_pages(logged_in):
    html = logged_in.get("/").get_data(as_text=True)
    assert 'href="/suppliers"' in html


def test_oversized_upload_is_refused_cleanly(logged_in, db_session):
    import io

    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, sku="A", stock=10)
    db_session.commit()
    big = b"sku,stock\n" + b"A,1\n" * 500_000
    response = logged_in.post("/stock/import", data={"file": (io.BytesIO(big), "big.csv")},
                              content_type="multipart/form-data")
    assert response.status_code == 413
    assert "larger than 1 MB" in response.get_data(as_text=True)
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 10


def test_product_edit_shows_stock_read_only(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=12)
    db_session.commit()
    html = logged_in.get(f"/products/{product.id}/edit").get_data(as_text=True)
    assert "<strong>12</strong>" in html
    assert f"/stock/change?product={product.id}" in html
    logged_in.post(f"/products/{product.id}/edit", data=_product_form(supplier.id, sku=product.sku, stock="99"))
    db_session.expire_all()
    assert db_session.get(Product, product.id).stock == 12


def test_note_error_shows_under_note(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=10)
    db_session.commit()
    html = logged_in.post("/stock/change", data={"product_id": product.id, "kind": "adjustment", "quantity": "-1", "note": ""}).get_data(as_text=True)
    assert html.index("note is required") > html.index('name="note"')


def test_new_product_form_starts_active(logged_in, db_session):
    make_supplier(db_session)
    db_session.commit()
    html = logged_in.get("/products/new").get_data(as_text=True)
    checkbox = re.search(r'<input[^>]*name="active"[^>]*>', html).group(0)
    assert "checked" in checkbox


def test_edit_form_keeps_inactive_unticked(logged_in, db_session):
    product = make_product(db_session, make_supplier(db_session), active=False)
    db_session.commit()
    html = logged_in.get(f"/products/{product.id}/edit").get_data(as_text=True)
    checkbox = re.search(r'<input[^>]*name="active"[^>]*>', html).group(0)
    assert "checked" not in checkbox


def test_inactive_products_listed_last_with_badge_and_edit_link(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="ZZ-ON", name="Zebra cups", stock=1, reorder_point=5)
    off = make_product(db_session, supplier, sku="AA-OFF", name="Apple syrup", stock=0, reorder_point=5, active=False)
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    assert html.index('data-sku="ZZ-ON"') < html.index('data-sku="AA-OFF"')
    row = html[html.index('data-sku="AA-OFF"'):].split("</tr>", 1)[0]
    assert "Inactive" in row and "Low" not in row
    assert 'data-days-left="—"' in row
    assert f'href="/products/{off.id}/edit"' in row


def _skus(html):
    return re.findall(r'data-sku="([^"]+)"', html)


def test_stock_rows_sorted_by_days_left(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="A", stock=10, daily_sales=2)
    make_product(db_session, supplier, sku="B", stock=2, daily_sales=2, reorder_point=1)
    make_product(db_session, supplier, sku="ZERO", stock=5, daily_sales=0)
    make_product(db_session, supplier, sku="OFF", stock=1, daily_sales=2, active=False)
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    assert _skus(html) == ["B", "A", "ZERO", "OFF"]
    assert "sorted by days left" in html


def _filter_shop(session):
    supplier = make_supplier(session)
    make_product(session, supplier, sku="LOW", stock=1, reorder_point=5)
    ordered = make_product(session, supplier, sku="ORD", stock=1, reorder_point=5)
    make_product(session, supplier, sku="OK1", stock=50, reorder_point=5)
    make_product(session, supplier, sku="OFF", stock=1, active=False)
    make_draft(session, supplier, [(ordered, 10)])
    session.commit()


@pytest.mark.parametrize("show, expected", [("low", ["LOW"]), ("ordered", ["ORD"]), ("ok", ["OK1"])])
def test_stock_filter_shows_one_status(logged_in, db_session, show, expected):
    _filter_shop(db_session)
    html = logged_in.get(f"/?show={show}").get_data(as_text=True)
    assert _skus(html) == expected
    link = re.search(rf'<a [^>]*data-filter="{show}"[^>]*>', html).group(0)
    assert 'aria-current="true"' in link
    assert re.search(r'data-filter="all"[^>]*>All <span class="count">4</span>', html)
    assert re.search(r'data-filter="low"[^>]*>Low <span class="count">1</span>', html)


@pytest.mark.parametrize("query", ["?show=%3Cscript%3E", "?show=LOW", "?show=", ""])
def test_stock_filter_unknown_shows_all(logged_in, db_session, query):
    _filter_shop(db_session)
    html = logged_in.get("/" + query).get_data(as_text=True)
    assert sorted(_skus(html)) == ["LOW", "OFF", "OK1", "ORD"]
    assert "&lt;script&gt;" not in html
    assert 'aria-current="true"' in re.search(r'<a [^>]*data-filter="all"[^>]*>', html).group(0)


def test_stock_tiles_and_banner(logged_in, db_session):
    kopi = make_supplier(db_session, name="Kopi Co", email="a@kopi.example")
    dairy = make_supplier(db_session, name="Dairy Co", email="b@dairy.example")
    beans = make_product(db_session, kopi, sku="BEANS", stock=1, unit_cost=Decimal("10.00"))
    milk = make_product(db_session, dairy, sku="MILK", stock=1, unit_cost=Decimal("3.50"))
    cups = make_product(db_session, dairy, sku="CUPS", stock=1, unit_cost=Decimal("1.00"))
    make_product(db_session, kopi, sku="FINE", stock=50)
    make_draft(db_session, kopi, [(beans, 4)])
    make_draft(db_session, dairy, [(milk, 2)])
    make_draft(db_session, dairy, [(cups, 3)]).status = "sent"
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    assert 'data-tile="active">4<' in html
    assert 'data-tile="suppliers">2<' in html
    assert 'data-tile="low">0<' in html  # every low product is on an open order
    assert 'data-tile="waiting">2<' in html
    assert 'data-tile="waiting-total">S$47.00<' in html
    assert 'data-tile="on-the-way">1<' in html
    assert "2 orders waiting for approval" in html
    banner = html[html.index('class="approval-banner"'):].split("</section>", 1)[0]
    assert "Kopi Co" in banner and "S$40.00" in banner and "Dairy Co" in banner and "S$7.00" in banner
    assert 'href="/orders?tab=waiting"' in banner


def test_days_left_bar(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_product(db_session, supplier, sku="HALF", stock=7, daily_sales=2)  # 3.5 days
    make_product(db_session, supplier, sku="LONG", stock=100, daily_sales=1)  # capped at 10
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    row = html[html.index('data-sku="HALF"'):].split("</tr>", 1)[0]
    assert "bar-5" in row
    row = html[html.index('data-sku="LONG"'):].split("</tr>", 1)[0]
    assert "bar-10" in row


def test_stock_page_empty_shop(logged_in, db_session):
    for query in ("", "?show=low"):
        html = logged_in.get("/" + query).get_data(as_text=True)
        for tile in ("active", "suppliers", "low", "waiting", "on-the-way"):
            assert f'data-tile="{tile}">0<' in html
        assert "No products yet." in html

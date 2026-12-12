import threading
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from restock import create_app
from restock.extensions import db
from restock.models import AuditEntry, PoLine, PurchaseOrder
from restock.services.app_settings import get_setting
from restock.services.checker import CheckResult, run_check, run_check_now, run_scheduled_check, start_background_checker
from restock.services.locks import CHECK_LOCK_ID, PREPARE_LOCK_ID, try_lock, wait_lock
from tests.helpers import make_product, make_supplier

T0 = datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)


def drafts():
    return list(db.session.scalars(select(PurchaseOrder).order_by(PurchaseOrder.id)))


def test_low_products_get_one_draft_per_supplier(db_session):
    a = make_supplier(db_session, "A", "a@a.example")
    b = make_supplier(db_session, "B", "b@b.example")
    for i in range(3):
        make_product(db_session, a, sku=f"A{i}", stock=1, reorder_point=5, reorder_qty=10 + i)
    make_product(db_session, b, sku="B0", stock=0, reorder_point=0, reorder_qty=7)
    make_product(db_session, b, sku="B1", stock=50, reorder_point=5)

    result = run_check("system")

    assert result == CheckResult(drafts_created=2, drafts_updated=0, products_added=4)
    orders = drafts()
    assert [(o.supplier_id, o.status, o.created_by, len(o.lines)) for o in orders] == [
        (a.id, "draft", "system", 3), (b.id, "draft", "system", 1)]
    for line in orders[0].lines:
        assert line.quantity == line.product.reorder_qty
        assert line.unit_cost == line.product.unit_cost


def test_no_second_order_while_one_is_open(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=1)
    assert run_check("system").drafts_created == 1
    again = run_check("system")
    assert again.summary == "nothing to order"
    for status in ("sent", "send_failed"):
        drafts()[0].status = status
        db_session.flush()
        assert run_check("system").summary == "nothing to order"
    assert len(drafts()) == 1


def test_new_low_product_joins_existing_draft(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, sku="P1", stock=1)
    p2 = make_product(db_session, s, sku="P2", stock=50)
    run_check("system")
    p2.stock = 0
    db_session.flush()

    result = run_check("manager")

    assert result == CheckResult(drafts_created=0, drafts_updated=1, products_added=1)
    assert len(drafts()) == 1
    assert len(drafts()[0].lines) == 2


def test_rejected_order_frees_the_product(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=1)
    run_check("system")
    drafts()[0].status = "rejected"
    db_session.flush()

    assert run_check("system").drafts_created == 1
    assert len(drafts()) == 2


def test_inactive_products_ignored(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=0, active=False)
    assert run_check("system").summary == "nothing to order"
    assert drafts() == []


def test_product_changed_while_on_open_order(db_session):
    s = make_supplier(db_session)
    other = make_supplier(db_session, "Other", "o@o.example")
    p = make_product(db_session, s, stock=1, reorder_qty=20)
    run_check("system")
    p.supplier = other
    p.reorder_qty = 99
    p.unit_cost = 99
    p.active = False
    db_session.flush()
    assert run_check("system").summary == "nothing to order"
    p.active = True
    db_session.flush()
    assert run_check("system").summary == "nothing to order"

    orders = drafts()
    assert len(orders) == 1
    line = orders[0].lines[0]
    assert (line.quantity, float(line.unit_cost)) == (20, 12.5)


def test_summary_wording():
    assert CheckResult(0, 0, 0).summary == "nothing to order"
    assert CheckResult(1, 0, 5).summary == "1 new draft, 5 products"
    assert CheckResult(2, 1, 6).summary == "2 new drafts, 1 draft updated, 6 products"
    assert CheckResult(0, 2, 1).summary == "2 drafts updated, 1 product"


def test_scheduled_check_respects_interval(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=1)
    assert run_scheduled_check(60, now=T0) is not None
    assert run_scheduled_check(60, now=T0 + timedelta(seconds=30)) is None
    assert run_scheduled_check(60, now=T0 + timedelta(seconds=55)) is not None


def test_check_records_time_summary_and_audit(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=1)

    run_check("manager", now=T0)

    assert datetime.fromisoformat(get_setting("last_check_at")) == T0
    assert get_setting("last_check_summary") == "1 new draft, 1 product"
    entries = list(db_session.scalars(select(AuditEntry).order_by(AuditEntry.id)))
    assert [(e.actor, e.action) for e in entries] == [("manager", "po.drafted"), ("manager", "check.run")]
    assert entries[0].target == drafts()[0].number
    assert entries[1].details == "1 new draft, 1 product"


def test_run_check_now_commits(db_session):
    s = make_supplier(db_session)
    make_product(db_session, s, stock=1)
    assert run_check_now().drafts_created == 1
    db_session.rollback()
    assert len(drafts()) == 1


def test_locks_are_free_on_sqlite(db_session):
    assert (PREPARE_LOCK_ID, CHECK_LOCK_ID) == (7340001, 7340002)
    assert try_lock(CHECK_LOCK_ID) is True
    assert wait_lock(CHECK_LOCK_ID) is True


def test_background_checker_not_started_on_sqlite(monkeypatch, tmp_path):
    # Always SQLite, even when TEST_DATABASE_URL is set, so no real checker thread can start.
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "sqlite.db").as_posix())
    monkeypatch.setenv("SECRET_KEY", "test-only-key")
    monkeypatch.setenv("RUN_CHECKER", "true")
    sqlite_app = create_app("testing")
    assert sqlite_app.config["RUN_CHECKER"] is True
    assert start_background_checker(sqlite_app) is None
    with sqlite_app.app_context():
        db.engine.dispose()


def test_background_checker_not_started_without_flag(app):
    app.config["RUN_CHECKER"] = False
    assert start_background_checker(app) is None


@pytest.mark.postgres
def test_two_checks_at_once_run_once(app):
    with app.app_context():
        s = make_supplier(db.session)
        make_product(db.session, s, stock=1)
        db.session.commit()
    barrier = threading.Barrier(2)
    results, errors = [], []

    def worker():
        try:
            with app.app_context():
                barrier.wait(timeout=10)
                results.append(run_scheduled_check(60, now=T0))
                db.session.remove()
        except Exception as exc:  # surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert errors == []
    assert len([r for r in results if r is not None]) == 1
    assert len(results) == 2
    with app.app_context():
        assert len(drafts()) == 1
        assert db.session.scalar(select(db.func.count()).select_from(PoLine)) == 1

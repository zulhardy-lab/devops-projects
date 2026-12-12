"""The stock check: drafts purchase orders for low products, once across pods."""
import logging
import random
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

from flask import Flask
from sqlalchemy import select

from restock.extensions import db
from restock.models import PoLine, Product, PurchaseOrder
from restock.services.app_settings import get_setting, set_setting
from restock.services.audit import record
from restock.services.locks import CHECK_LOCK_ID, try_lock, wait_lock
from restock.services.stock import open_product_ids

log = logging.getLogger(__name__)

LAST_CHECK_AT = "last_check_at"
LAST_CHECK_SUMMARY = "last_check_summary"
INTERVAL_FRACTION = 0.9


def _count(n: int, singular: str) -> str:
    return f"{n} {singular}" if n == 1 else f"{n} {singular}s"


@dataclass
class CheckResult:
    drafts_created: int
    drafts_updated: int
    products_added: int

    @property
    def summary(self) -> str:
        if self.products_added == 0:
            return "nothing to order"
        parts = []
        if self.drafts_created:
            parts.append(f"{self.drafts_created} new {'draft' if self.drafts_created == 1 else 'drafts'}")
        if self.drafts_updated:
            parts.append(f"{self.drafts_updated} {'draft' if self.drafts_updated == 1 else 'drafts'} updated")
        parts.append(_count(self.products_added, "product"))
        return ", ".join(parts)


def run_check(actor: str, now: datetime | None = None) -> CheckResult:
    """Draft orders for low products not already on an open order. Takes no lock and does not commit."""
    now = now or datetime.now(timezone.utc)
    on_open_order = open_product_ids()
    low = db.session.scalars(
        select(Product).where(Product.active, Product.stock <= Product.reorder_point)
        .order_by(Product.supplier_id, Product.name)
    )
    by_supplier: dict[int, list[Product]] = {}
    for product in low:
        if product.id not in on_open_order:
            by_supplier.setdefault(product.supplier_id, []).append(product)

    created = updated = added = 0
    for supplier_id, products in by_supplier.items():
        draft = db.session.scalars(
            select(PurchaseOrder).where(PurchaseOrder.supplier_id == supplier_id, PurchaseOrder.status == "draft")
            .order_by(PurchaseOrder.id).with_for_update()
        ).first()  # row lock: an approve in flight finishes first, so we never add a line to an order already sent
        is_new = draft is None
        if is_new:
            draft = PurchaseOrder(supplier_id=supplier_id, status="draft", created_by=actor)
            db.session.add(draft)
        for product in products:
            draft.lines.append(PoLine(product=product, quantity=product.reorder_qty, unit_cost=product.unit_cost))
        added += len(products)
        if is_new:
            db.session.flush()  # the number comes from the id
            record(actor, "po.drafted", draft.number, _count(len(products), "line"))
            created += 1
        else:
            updated += 1

    result = CheckResult(created, updated, added)
    set_setting(LAST_CHECK_AT, now.astimezone(timezone.utc).isoformat())
    set_setting(LAST_CHECK_SUMMARY, result.summary)
    record(actor, "check.run", details=result.summary)
    return result


def run_check_now(actor: str = "manager") -> CheckResult | None:
    """The manager's button: waits briefly for the check lock, ignores when the last check ran."""
    if not wait_lock(CHECK_LOCK_ID):
        db.session.rollback()
        return None
    result = run_check(actor)
    db.session.commit()
    return result


def run_scheduled_check(interval_seconds: int, now: datetime | None = None) -> CheckResult | None:
    """The background check: skips if another pod holds the lock or a check ran recently."""
    now = now or datetime.now(timezone.utc)
    if not try_lock(CHECK_LOCK_ID):
        db.session.rollback()
        return None
    last = get_setting(LAST_CHECK_AT)
    if last is not None and (now - datetime.fromisoformat(last)).total_seconds() < INTERVAL_FRACTION * interval_seconds:
        db.session.rollback()
        return None
    result = run_check("system", now)
    db.session.commit()
    return result


def _loop(app: Flask, interval: int) -> None:
    stop = threading.Event()  # only ever times out; it is the loop's sleep
    stop.wait(random.uniform(5, 15))  # spread workers out
    while True:
        try:
            with app.app_context():
                try:
                    result = run_scheduled_check(interval)
                    if result is not None:
                        log.info("stock check: %s", result.summary)
                except Exception:
                    log.exception("stock check failed")
                    db.session.rollback()
                finally:
                    db.session.remove()
        except Exception:
            log.exception("stock checker loop error")
        stop.wait(interval)


def start_background_checker(app: Flask) -> threading.Thread | None:
    if not app.config.get("RUN_CHECKER"):
        return None
    with app.app_context():
        if db.engine.dialect.name != "postgresql":
            return None
    thread = threading.Thread(
        target=_loop, args=(app, app.config["CHECK_INTERVAL_SECONDS"]), name="restock-checker", daemon=True)
    thread.start()
    return thread

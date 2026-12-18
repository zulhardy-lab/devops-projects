"""The demo shop: four suppliers, thirty café products and three months of history, and the reset that restores them.

Tuning (so a demo always has something to order): after one simulated day exactly three products are certain
to be low, one more may be, and the rest stay well stocked. Every supplier address ends in `.example`, a
reserved name that can never be a real mailbox."""
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, func, select

from restock.extensions import db
from restock.models import PoLine, Product, PurchaseOrder, StockMovement, Supplier
from restock.services.audit import record
from restock.services.locks import CHECK_LOCK_ID, wait_lock
from restock.services.mailer import SHOP_NAME
from restock.services.periods import local_today
from restock.services.sample_history import add_sample_history

__all__ = ["SHOP_NAME", "reset_demo_data", "seed_demo_data"]

# name, email, lead time in days
SUPPLIERS = [
    ("Kopi Tiam Roasters", "orders@kopitiamroasters.example", 3),
    ("Sunrise Dairy Singapore", "orders@sunrisedairy.example", 2),
    ("Tiong Bahru Bakery Supply", "orders@tbbakerysupply.example", 1),
    ("PackRight Supplies", "orders@packright.example", 5),
]

# supplier index, sku, name, unit, stock, reorder point, reorder quantity, unit cost (SGD), daily sales
PRODUCTS = [
    (0, "KB-ARB-1KG", "Arabica house blend beans", "1 kg bag", 9, 8, 20, "38.00", 4),
    (0, "KB-ROB-1KG", "Robusta kopi beans (Nanyang roast)", "1 kg bag", 40, 10, 24, "24.50", 6),
    (0, "KB-DEC-500G", "Decaf beans", "500 g bag", 8, 2, 6, "21.00", 1),
    (0, "KB-ESP-1KG", "Espresso blend beans", "1 kg bag", 40, 9, 20, "41.00", 5),
    (0, "TEA-BLK-500G", "Black tea leaves (teh)", "500 g bag", 12, 3, 10, "16.80", 2),
    (0, "SYR-GM-1L", "Gula melaka syrup", "1 L bottle", 12, 3, 6, "14.50", 2),
    (0, "CHO-PWD-1KG", "Chocolate powder", "1 kg tin", 10, 3, 6, "18.90", 2),
    (1, "MLK-EVAP-390G", "Evaporated milk", "390 g tin", 34, 24, 72, "1.85", 12),
    (1, "MLK-COND-380G", "Sweetened condensed milk", "380 g tin", 30, 16, 48, "2.10", 8),
    (1, "MLK-FRESH-2L", "Fresh milk", "2 L bottle", 36, 20, 40, "5.60", 10),
    (1, "MLK-OAT-1L", "Oat milk", "1 L pack", 24, 10, 24, "4.20", 5),
    (1, "CRM-WHIP-1L", "Whipping cream", "1 L pack", 12, 4, 8, "8.90", 2),
    (1, "BTR-UNS-250G", "Unsalted butter", "250 g block", 14, 6, 12, "5.80", 3),
    (1, "EGG-TRAY-30", "Eggs", "tray of 30", 7, 6, 12, "6.50", 3),
    (2, "BRD-WHT-LOAF", "Thick-cut white bread", "loaf", 62, 30, 60, "2.80", 15),
    (2, "BRD-WHM-LOAF", "Wholemeal bread", "loaf", 20, 8, 16, "3.40", 4),
    (2, "KAYA-400G", "Homemade kaya", "400 g jar", 20, 8, 16, "6.20", 4),
    (2, "BKY-CRO-12", "Butter croissants, frozen", "box of 12", 7, 6, 10, "14.40", 3),
    (2, "BKY-PAN-24", "Pandan buns, frozen", "tray of 24", 12, 4, 8, "11.20", 2),
    (2, "BKY-TART-24", "Egg tart shells", "box of 24", 11, 4, 8, "9.80", 2),
    (2, "SPR-PB-340G", "Peanut butter", "340 g jar", 8, 2, 6, "7.30", 1),
    (3, "CUP-HOT-8OZ", "Paper cups 8 oz", "sleeve of 50", 40, 16, 40, "4.90", 8),
    (3, "CUP-HOT-12OZ", "Paper cups 12 oz", "sleeve of 50", 30, 12, 30, "5.90", 6),
    (3, "CUP-ICE-16OZ", "Cold cups 16 oz", "sleeve of 50", 28, 12, 30, "6.80", 6),
    (3, "LID-HOT-8OZ", "Hot cup lids 8 oz", "sleeve of 50", 40, 16, 40, "3.20", 8),
    (3, "LID-DOME-16OZ", "Dome lids 16 oz", "sleeve of 50", 28, 12, 30, "3.90", 6),
    (3, "STR-PAPER-100", "Paper straws", "pack of 100", 20, 8, 20, "3.50", 4),
    (3, "NAP-WHT-500", "Paper napkins", "pack of 500", 15, 6, 12, "4.60", 3),
    (3, "BAG-TKO-100", "Takeaway paper bags", "pack of 100", 14, 4, 8, "12.00", 2),
    (3, "BOX-PST-50", "Pastry boxes", "pack of 50", 9, 2, 6, "18.00", 1),
]


def seed_demo_data(today: date | None = None) -> bool:
    """Adds the demo shop, with sample history up to yesterday, if there are no suppliers and no products.
    Does not commit."""
    existing = db.session.scalar(select(func.count()).select_from(Supplier)) + db.session.scalar(
        select(func.count()).select_from(Product)
    )
    if existing:
        return False
    suppliers = [Supplier(name=name, email=email, lead_time_days=days) for name, email, days in SUPPLIERS]
    db.session.add_all(suppliers)
    for index, sku, name, unit, stock, point, qty, cost, sales in PRODUCTS:
        db.session.add(
            Product(sku=sku, name=name, unit=unit, stock=stock, reorder_point=point, reorder_qty=qty,
                    unit_cost=Decimal(cost), daily_sales=sales, supplier=suppliers[index])
        )
    db.session.flush()
    add_sample_history(today or local_today())
    return True


def _lock_shop() -> None:
    """Waits for order actions and stock writes in flight to finish, taking the rows in the same order they do
    (orders, then products, by id), so the deletes below never deadlock or break a foreign key."""
    for model in (PurchaseOrder, Product):
        db.session.execute(select(model.id).order_by(model.id).with_for_update()).all()


def _clear_shop() -> None:
    """Empties the shop in foreign-key order. Keeps the audit log and the app settings (the session key)."""
    for model in (PoLine, PurchaseOrder, StockMovement, Product, Supplier):
        db.session.execute(delete(model))
    db.session.expunge_all()  # SQLite reuses ids: no object from before may stand in for a new row


def reset_demo_data(actor: str = "manager") -> bool:
    """Back to the starting shop. False, with nothing written, if a stock check holds the lock."""
    if not wait_lock(CHECK_LOCK_ID):
        db.session.rollback()
        return False
    _lock_shop()
    _clear_shop()
    seed_demo_data()
    record(actor, "demo.reset", details="demo shop restored")
    db.session.commit()
    return True

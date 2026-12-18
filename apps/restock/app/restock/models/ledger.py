from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from restock.extensions import db
from restock.models._types import ACTORS, MOVEMENT_REASONS, TZ, WASTE_REASONS, one_of, utcnow
from restock.models.catalog import Product


class StockMovement(db.Model):
    __tablename__ = "stock_movements"
    __table_args__ = (
        one_of("reason", MOVEMENT_REASONS, "ck_stock_movements_reason"),
        one_of("actor", ACTORS, "ck_stock_movements_actor"),
        one_of("waste_reason", tuple(WASTE_REASONS), "ck_stock_movements_waste_reason"),
        CheckConstraint(
            "(reason = 'waste' AND waste_reason IS NOT NULL AND unit_cost IS NOT NULL AND change < 0) "
            "OR (reason <> 'waste' AND waste_reason IS NULL AND unit_cost IS NULL)",
            name="ck_stock_movements_waste_fields",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    change: Mapped[int] = mapped_column(Integer, nullable=False)
    stock_after: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    actor: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    # Waste only: why, and the product's unit cost at that moment, so a later price change leaves the figure alone.
    waste_reason: Mapped[str | None] = mapped_column(String(16))
    unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))

    product: Mapped[Product] = relationship()


class AuditEntry(db.Model):
    __tablename__ = "audit_log"
    __table_args__ = (one_of("actor", ACTORS, "ck_audit_log_actor"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(16), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    target: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    details: Mapped[str] = mapped_column(Text, nullable=False, default="")

from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column, relationship

from restock.config import DISPLAY_TIMEZONE
from restock.extensions import db
from restock.models._types import ACTORS, PO_STATUSES, TZ, one_of, utcnow
from restock.models.catalog import Product, Supplier


class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        one_of("status", PO_STATUSES, "ck_purchase_orders_status"),
        one_of("created_by", ACTORS, "ck_purchase_orders_created_by"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft")
    created_by: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(TZ, nullable=False, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(TZ)
    received_at: Mapped[datetime | None] = mapped_column(TZ)
    rejected_at: Mapped[datetime | None] = mapped_column(TZ)
    reject_reason: Mapped[str | None] = mapped_column(String(200))
    email_text: Mapped[str | None] = mapped_column(Text)
    send_error: Mapped[str | None] = mapped_column(String(300))

    supplier: Mapped[Supplier] = relationship()
    lines: Mapped[list["PoLine"]] = relationship(
        back_populates="po",
        cascade="all, delete-orphan",
        order_by=lambda: select(Product.name).where(Product.id == PoLine.product_id).scalar_subquery(),
    )

    @property
    def number(self) -> str:
        """The year is the café's (Singapore) year, so an order made just after midnight on 1 January gets the
        new year. SQLite hands back naive datetimes; they are UTC."""
        created = self.created_at if self.created_at.tzinfo else self.created_at.replace(tzinfo=timezone.utc)
        return f"PO-{created.astimezone(ZoneInfo(DISPLAY_TIMEZONE)).year}-{self.id:04d}"

    @property
    def total(self) -> Decimal:
        return sum((line.quantity * line.unit_cost for line in self.lines), Decimal("0"))


class PoLine(db.Model):
    __tablename__ = "po_lines"
    __table_args__ = (
        UniqueConstraint("po_id", "product_id", name="uq_po_line_product"),
        CheckConstraint("quantity > 0", name="ck_po_lines_quantity_pos"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), nullable=False)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    po: Mapped[PurchaseOrder] = relationship(back_populates="lines")
    product: Mapped[Product] = relationship()

from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from restock.extensions import db


class Supplier(db.Model):
    __tablename__ = "suppliers"
    __table_args__ = (CheckConstraint("lead_time_days >= 0", name="ck_suppliers_lead_time_nonneg"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    products: Mapped[list["Product"]] = relationship(back_populates="supplier", order_by="Product.name")


class Product(db.Model):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("stock >= 0", name="ck_products_stock_nonneg"),
        CheckConstraint("reorder_point >= 0", name="ck_products_reorder_point_nonneg"),
        CheckConstraint("reorder_qty > 0", name="ck_products_reorder_qty_pos"),
        CheckConstraint("unit_cost >= 0", name="ck_products_unit_cost_nonneg"),
        CheckConstraint("daily_sales >= 0", name="ck_products_daily_sales_nonneg"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    unit: Mapped[str] = mapped_column(String(40), nullable=False)
    stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reorder_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    daily_sales: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False)
    active: Mapped[bool] = mapped_column(nullable=False, default=True)

    supplier: Mapped[Supplier] = relationship(back_populates="products")

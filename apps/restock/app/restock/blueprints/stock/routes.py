from decimal import Decimal

from flask import flash, redirect, render_template, request, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from wtforms.fields import SelectChoice

from restock.blueprints.stock import bp
from restock.blueprints.stock.forms import ImportForm, ProductForm, StockChangeForm
from restock.extensions import db
from restock.models import Product, PurchaseOrder, Supplier
from restock.services import audit
from restock.services.app_settings import get_setting
from restock.services.checker import LAST_CHECK_AT, LAST_CHECK_SUMMARY
from restock.services.periods import local_today
from restock.services.spending import month_spend
from restock.services.stock import (
    MAX_CSV_BYTES,
    STOCK_FILTERS,
    CsvImportError,
    StockError,
    adjust,
    apply_change,
    days_left,
    import_stock_csv,
    lock_products,
    count_by_status,
    filter_stock_rows,
    open_product_ids,
    product_status,
    record_sale,
    record_waste,
    sort_stock_rows,
)


@bp.get("/")
def index():
    # Inactive products come last, greyed out, so they can still be found and switched back on.
    products = db.session.scalars(select(Product)).all()
    on_order = open_product_ids()
    rows = [
        (p, product_status(p, p.id in on_order), days_left(p)) if p.active else (p, "inactive", None)
        for p in products
    ]
    show = request.args.get("show")
    show = show if show in STOCK_FILTERS else "all"
    open_orders = db.session.scalars(
        select(PurchaseOrder).where(PurchaseOrder.status.in_(("draft", "sent"))).order_by(PurchaseOrder.id)
    ).all()
    drafts = [po for po in open_orders if po.status == "draft"]
    active = [p for p in products if p.active]
    counts = count_by_status(rows)
    tiles = {
        "active": len(active),
        "suppliers": len({p.supplier_id for p in active}),
        "low": counts["low"],
        "waiting": len(drafts),
        "waiting_total": sum((po.total for po in drafts), Decimal("0")),
        "on_the_way": sum(1 for po in open_orders if po.status == "sent"),
        "spent_month": month_spend(local_today()),
    }
    return render_template(
        "stock/index.html",
        rows=sort_stock_rows(filter_stock_rows(rows, show)),
        show=show,
        counts=counts,
        tiles=tiles,
        drafts=drafts,
        waiting=len(drafts),
        last_check_at=get_setting(LAST_CHECK_AT),
        last_check_summary=get_setting(LAST_CHECK_SUMMARY),
    )


def _supplier_choices(form) -> bool:
    suppliers = db.session.scalars(select(Supplier).order_by(Supplier.name)).all()
    form.supplier_id.choices = [SelectChoice(s.id, s.name) for s in suppliers]
    return bool(suppliers)


def _sku_taken(sku: str, own_id: int | None) -> bool:
    other = db.session.scalar(select(Product).where(Product.sku == sku))
    return other is not None and other.id != own_id


def _save_product(product: Product | None, form: ProductForm) -> bool:
    creating = product is None
    if _sku_taken(form.sku.data, None if creating else product.id):
        form.sku.errors.append("This SKU is already used by another product.")
        return False
    if creating:
        product = Product(stock=0)
        db.session.add(product)
    initial_stock = form.stock.data if creating else 0
    form.populate_obj(product)
    if creating:
        product.stock = 0  # the opening stock goes in through the ledger below
    try:
        db.session.flush()
        if creating and initial_stock > 0:
            apply_change(product, initial_stock, "adjustment", "manager", "Opening stock")
    except IntegrityError:
        db.session.rollback()
        form.sku.errors.append("This SKU is already used by another product.")
        return False
    audit.record("manager", "product.created" if creating else "product.updated", target=product.sku)
    db.session.commit()
    flash(f"Product {product.sku} saved.", "success")
    return True


@bp.route("/products/new", methods=["GET", "POST"])
def product_new():
    form = ProductForm()
    if not _supplier_choices(form):
        flash("Add a supplier before adding products.", "warning")
        return redirect(url_for("suppliers.new"))
    if form.validate_on_submit() and _save_product(None, form):
        return redirect(url_for("stock.index"))
    return render_template("stock/product_form.html", form=form, title="New product")


@bp.route("/products/<int:id>/edit", methods=["GET", "POST"])
def product_edit(id: int):
    product = db.get_or_404(Product, id)
    form = ProductForm(obj=product)
    del form.stock  # stock changes through the ledger (sale, adjustment, import), not by editing the product
    _supplier_choices(form)
    if form.validate_on_submit() and _save_product(product, form):
        return redirect(url_for("stock.index"))
    return render_template("stock/product_form.html", form=form, title=f"Edit {product.sku}", product=product)


@bp.route("/stock/change", methods=["GET", "POST"])
def change():
    form = StockChangeForm()
    products = db.session.scalars(select(Product).where(Product.active).order_by(Product.name)).all()
    form.product_id.choices = [SelectChoice(p.id, f"{p.name} ({p.sku}), {p.stock} in stock") for p in products]
    if request.method == "GET":  # ?product=<id> preselects a product
        wanted = request.args.get("product", type=int)
        if wanted in {p.id for p in products}:
            form.product_id.data = wanted
    if form.validate_on_submit():
        product = lock_products([form.product_id.data])[form.product_id.data]
        details = ""
        try:
            if form.kind.data == "sale":
                record_sale(product, form.quantity.data)
                action, text = "stock.sale", f"Sold {form.quantity.data} of {product.sku}."
            elif form.kind.data == "waste":
                record_waste(product, form.quantity.data, form.waste_reason.data, form.note.data)
                action, text = "stock.wasted", f"Recorded {form.quantity.data} of {product.sku} as waste."
                details = f"{form.quantity.data} {form.waste_reason.data}, "
            else:
                adjust(product, form.quantity.data, form.note.data or "")
                action, text = "stock.adjusted", f"Adjusted {product.sku} by {form.quantity.data:+d}."
        except StockError as error:
            db.session.rollback()
            (form.note if "note" in str(error) else form.quantity).errors.append(str(error))
        else:
            audit.record("manager", action, target=product.sku, details=f"{details}now {product.stock}")
            db.session.commit()
            flash(text, "success")
            return redirect(url_for("stock.index"))
    return render_template("stock/change.html", form=form)


@bp.app_errorhandler(413)
def too_large(error):
    if request.path == url_for("stock.import_csv"):
        problems = ["The file is larger than 1 MB."]
        return render_template("stock/import.html", form=ImportForm(formdata=None), problems=problems), 413
    return "The request is too large.", 413


@bp.route("/stock/import", methods=["GET", "POST"])
def import_csv():
    form = ImportForm()
    problems: list[str] = []
    if form.validate_on_submit():
        data = form.file.data.read(MAX_CSV_BYTES + 1)
        try:
            result = import_stock_csv(data)
        except CsvImportError as error:
            db.session.rollback()
            problems = error.problems
        else:
            db.session.commit()
            flash(f"Stock count imported: {result.changed} changed, {result.unchanged} unchanged.", "success")
            return redirect(url_for("stock.index"))
    return render_template("stock/import.html", form=form, problems=problems)

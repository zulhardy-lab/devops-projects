from flask import flash, redirect, render_template, request, url_for
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from wtforms.fields import SelectChoice

from restock.blueprints.stock import bp
from restock.blueprints.stock.forms import ImportForm, ProductForm, StockChangeForm
from restock.extensions import db
from restock.models import Product, PurchaseOrder, Supplier
from restock.services import audit
from restock.services.app_settings import get_setting
from restock.services.checker import LAST_CHECK_AT, LAST_CHECK_SUMMARY
from restock.services.stock import (
    MAX_CSV_BYTES,
    CsvImportError,
    StockError,
    adjust,
    apply_change,
    days_left,
    import_stock_csv,
    lock_products,
    open_product_ids,
    product_status,
    record_sale,
)


@bp.get("/")
def index():
    # Inactive products come last, greyed out, so they can still be found and switched back on.
    products = db.session.scalars(select(Product).order_by(Product.active.desc(), Product.name)).all()
    on_order = open_product_ids()
    rows = [
        (p, product_status(p, p.id in on_order), days_left(p)) if p.active else (p, "inactive", None)
        for p in products
    ]
    waiting = db.session.scalar(
        select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.status == "draft")
    )
    return render_template(
        "stock/index.html",
        rows=rows,
        waiting=waiting,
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
        try:
            if form.kind.data == "sale":
                record_sale(product, form.quantity.data)
                action, text = "stock.sale", f"Sold {form.quantity.data} of {product.sku}."
            else:
                adjust(product, form.quantity.data, form.note.data or "")
                action, text = "stock.adjusted", f"Adjusted {product.sku} by {form.quantity.data:+d}."
        except StockError as error:
            db.session.rollback()
            (form.note if "note" in str(error) else form.quantity).errors.append(str(error))
        else:
            audit.record("manager", action, target=product.sku, details=f"now {product.stock}")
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

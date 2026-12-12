from flask import flash, redirect, render_template, url_for
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from restock.blueprints.suppliers import bp
from restock.blueprints.suppliers.forms import SupplierForm
from restock.extensions import db
from restock.models import Supplier
from restock.services import audit


@bp.get("")
def index():
    suppliers = db.session.scalars(select(Supplier).order_by(Supplier.name)).all()
    return render_template("suppliers/index.html", suppliers=suppliers)


def _save(supplier: Supplier | None, form: SupplierForm):
    """Create or update from a valid form. Returns True when saved, False on a duplicate name."""
    creating = supplier is None
    duplicate = db.session.scalar(select(Supplier).where(Supplier.name == form.name.data))
    if duplicate is not None and (creating or duplicate.id != supplier.id):
        form.name.errors.append("Another supplier already has this name.")
        return False
    if creating:
        supplier = Supplier()
        db.session.add(supplier)
    form.populate_obj(supplier)
    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        form.name.errors.append("Another supplier already has this name.")
        return False
    audit.record("manager", "supplier.created" if creating else "supplier.updated", target=supplier.name)
    db.session.commit()
    flash(f"Supplier {supplier.name} saved.", "success")
    return True


@bp.route("/new", methods=["GET", "POST"])
def new():
    form = SupplierForm()
    if form.validate_on_submit() and _save(None, form):
        return redirect(url_for("suppliers.index"))
    return render_template("suppliers/form.html", form=form, title="New supplier")


@bp.route("/<int:id>/edit", methods=["GET", "POST"])
def edit(id: int):
    supplier = db.get_or_404(Supplier, id)
    form = SupplierForm(obj=supplier)
    if form.validate_on_submit() and _save(supplier, form):
        return redirect(url_for("suppliers.index"))
    return render_template("suppliers/form.html", form=form, title=f"Edit {supplier.name}")

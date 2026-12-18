from decimal import Decimal

from flask_wtf import FlaskForm
from flask_wtf.file import FileField, FileRequired
from wtforms import BooleanField, DecimalField, IntegerField, SelectField, StringField, TextAreaField
from wtforms.fields import SelectChoice
from wtforms.validators import InputRequired, Length, NumberRange, Optional, ValidationError

from restock.models._types import WASTE_REASONS

MAX_INT = 100000


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class ProductForm(FlaskForm):
    sku = StringField("SKU", filters=[_strip], validators=[InputRequired(), Length(max=32)])
    name = StringField("Name", filters=[_strip], validators=[InputRequired(), Length(max=120)])
    unit = StringField("Unit", filters=[_strip], validators=[InputRequired(), Length(max=40)])
    stock = IntegerField("Stock now", validators=[InputRequired(), NumberRange(0, MAX_INT)])
    reorder_point = IntegerField("Reorder point", validators=[InputRequired(), NumberRange(0, MAX_INT)])
    reorder_qty = IntegerField("Reorder quantity", validators=[InputRequired(), NumberRange(1, MAX_INT)])
    unit_cost = DecimalField(
        "Unit cost (S$)", places=2, validators=[InputRequired(), NumberRange(Decimal("0"), Decimal("99999.99"))]
    )
    daily_sales = IntegerField("Typical daily sales", validators=[InputRequired(), NumberRange(0, MAX_INT)])
    supplier_id = SelectField("Supplier", coerce=int, validators=[InputRequired()])
    active = BooleanField("Active", default=True)  # a new product starts active; edit shows the stored value


class StockChangeForm(FlaskForm):
    product_id = SelectField("Product", coerce=int, validators=[InputRequired()])
    kind = SelectField("Kind", choices=[
        SelectChoice("sale", "Sale (takes stock out)"),
        SelectChoice("adjustment", "Adjustment (up or down)"),
        SelectChoice("waste", "Waste (thrown away)"),
    ])
    # No Optional() here: it would skip validate_waste_reason when nothing is chosen.
    waste_reason = SelectField("Waste reason", default="", choices=[
        SelectChoice("", "Choose a reason"),
        *(SelectChoice(value, label) for value, label in WASTE_REASONS.items()),
    ])
    quantity = IntegerField("Quantity", validators=[InputRequired(), NumberRange(-MAX_INT, MAX_INT)])
    note = TextAreaField("Note (needed for an adjustment)", filters=[_strip], validators=[Optional(), Length(max=200)])

    def validate_quantity(self, field):
        if self.kind.data == "sale" and field.data is not None and field.data < 1:
            raise ValidationError("A sale must be at least 1.")
        if self.kind.data == "waste" and field.data is not None and field.data < 1:
            raise ValidationError("Waste must be at least 1.")

    def validate_waste_reason(self, field):
        if self.kind.data == "waste" and not field.data:
            raise ValidationError("Choose a reason for the waste.")
        if self.kind.data != "waste" and field.data:
            raise ValidationError("A reason is only for waste. Set Kind to Waste, or clear the reason.")


class ImportForm(FlaskForm):
    file = FileField("CSV file", validators=[FileRequired()])

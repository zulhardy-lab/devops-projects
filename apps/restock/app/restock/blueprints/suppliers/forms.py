from flask_wtf import FlaskForm
from wtforms import IntegerField, StringField
from wtforms.validators import InputRequired, Length, NumberRange, Regexp

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"  # no whitespace or newlines: the address goes into a mail header


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class SupplierForm(FlaskForm):
    name = StringField("Name", filters=[_strip], validators=[InputRequired(), Length(min=1, max=80)])
    email = StringField(
        "Email",
        filters=[_strip],
        validators=[InputRequired(), Length(max=254), Regexp(EMAIL_PATTERN, message="Enter a valid email address.")],
    )
    lead_time_days = IntegerField("Lead time (days)", validators=[InputRequired(), NumberRange(0, 365)])

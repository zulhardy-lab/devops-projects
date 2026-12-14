from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField
from wtforms.validators import Length


class LoginForm(FlaskForm):
    username = StringField("User name", validators=[Length(max=100)])
    password = PasswordField("Password", validators=[Length(max=200)])

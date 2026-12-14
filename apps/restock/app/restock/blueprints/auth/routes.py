from flask import current_app, redirect, render_template, request

from restock.blueprints.auth import bp
from restock.blueprints.auth.forms import LoginForm
from restock.extensions import db, limiter
from restock.services import audit
from restock.services.auth import check_credentials, login_user, logout_user, safe_next


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def login():
    form = LoginForm()
    next_url = safe_next(request.values.get("next"))
    failed = False
    if form.validate_on_submit():
        username = form.username.data or ""
        if check_credentials(username, form.password.data or ""):
            login_user()
            audit.record("manager", "login.ok", target=username[:80])
            db.session.commit()
            return redirect(next_url)
        audit.record("system", "login.failed", target=username[:80])
        db.session.commit()
        failed = True
    elif form.is_submitted():
        failed = True  # a missing or bad CSRF token on a rendered form: ask again
    configured = bool(current_app.config.get("MANAGER_PASSWORD"))
    return render_template("auth/login.html", form=form, next_url=next_url, failed=failed, configured=configured)


@bp.post("/logout")
def logout():
    logout_user()
    return redirect("/login")

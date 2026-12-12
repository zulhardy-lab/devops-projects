from urllib.parse import urlsplit

from flask import current_app, flash, redirect, request
from flask_wtf.csrf import CSRFError


def client_ip() -> str:
    """The visitor's address for rate limits. CF-Connecting-IP is only trusted behind Cloudflare."""
    if current_app.config.get("TRUST_CLOUDFLARE"):
        forwarded = request.headers.get("CF-Connecting-IP", "").strip()
        if forwarded:
            return forwarded
    return request.remote_addr or "unknown"


CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; "
    "frame-ancestors 'none'; form-action 'self'"
)


def _security_headers(response):
    response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


def _same_site_referrer() -> str:
    """The page the form came from, as a path on this site, or `/`."""
    from restock.services.auth import safe_next

    parts = urlsplit(request.referrer or "")
    if parts.netloc != request.host:
        return "/"
    return safe_next(parts.path + (f"?{parts.query}" if parts.query else ""))


def _csrf_error(_error):
    """A form posted with a missing or stale token, usually after the session cookie expired: send the person
    somewhere useful instead of a bare 400."""
    from restock.services.auth import is_logged_in

    if not is_logged_in():
        flash("Your session expired; please sign in again.", "warning")
        return redirect("/login")
    flash("The form expired; please try again.", "warning")
    return redirect(_same_site_referrer())


def register(app) -> None:
    app.after_request(_security_headers)
    app.register_error_handler(CSRFError, _csrf_error)

from flask import current_app, request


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


def register(app) -> None:
    app.after_request(_security_headers)

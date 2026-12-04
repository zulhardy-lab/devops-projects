from flask import current_app, request


def client_ip() -> str:
    """The visitor's address for rate limits. CF-Connecting-IP is only trusted behind Cloudflare."""
    if current_app.config.get("TRUST_CLOUDFLARE"):
        forwarded = request.headers.get("CF-Connecting-IP", "").strip()
        if forwarded:
            return forwarded
    return request.remote_addr or "unknown"

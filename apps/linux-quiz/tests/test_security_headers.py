"""Security headers on every response, and an app shell the CSP does not have to loosen for (spec §6.2)."""
import re

CSP = ("default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'self'; "
       "frame-ancestors 'none'; form-action 'self'")


def test_csp_and_headers(client):
    for path in ("/", "/healthz", "/no-such-page"):
        response = client.get(path)
        assert response.headers["Content-Security-Policy"] == CSP, path
        assert response.headers["X-Content-Type-Options"] == "nosniff", path
        assert response.headers["Referrer-Policy"] == "same-origin", path


def test_shell_has_no_inline_script_or_style(client):
    html = client.get("/").get_data(as_text=True)
    assert "<nav" in html and "Linux Troubleshooting" in html
    assert 'style="' not in html
    assert "<style" not in html
    for tag in re.findall(r"<script\b[^>]*>", html):
        assert "src=" in tag, tag
    assert "fonts.googleapis" not in html and "cdn" not in html.lower()


def test_static_assets_served(client):
    for path in ("/static/css/theme.css", "/static/vendor/bootstrap/bootstrap.min.css",
                 "/static/fonts/Inter-Regular.woff2"):
        response = client.get(path)
        assert response.status_code == 200, path
        response.close()

"""The RestockR layout: brand, sidebar, page titles, and templates the Content-Security-Policy can render."""
import re
from pathlib import Path

import pytest

from tests.helpers import make_draft, make_product, make_supplier

TEMPLATES = Path(__file__).resolve().parents[1] / "app" / "restock" / "templates"
WORDMARK = 'Restock<span class="brand-r">R</span>'
PAGES = ["/", "/orders", "/spending", "/suppliers", "/audit", "/demo", "/stock/change", "/stock/import", "/products/new"]


def test_templates_have_no_inline_style_or_script():
    # The CSP (default-src 'self') blocks inline styles and scripts in the browser, but not in tests.
    # templates/email/ is excluded: email clients need inline styles and the CSP does not apply there.
    checked = 0
    for path in TEMPLATES.rglob("*.html"):
        if "email" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"\sstyle\s*=", text), path
        assert not re.search(r"<script(?![^>]*\bsrc=)", text), path
        checked += 1
    assert checked > 10


def test_logo_served_and_used_as_favicon(client):
    logo = client.get("/static/img/logo.svg")
    assert logo.status_code == 200
    assert "<svg" in logo.get_data(as_text=True)
    assert 'rel="icon" href="/static/img/logo.svg"' in client.get("/login").get_data(as_text=True)


@pytest.mark.parametrize("path", PAGES)
def test_every_page_uses_the_layout(logged_in, db_session, path):
    make_supplier(db_session)  # /products/new sends you to add a supplier first when there is none
    db_session.commit()
    response = logged_in.get(path)
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert 'class="app-sidebar"' in html
    assert WORDMARK in html
    assert re.search(r"<title>[^<]+ - RestockR</title>", html)


def test_sidebar_marks_current_page_and_counts_drafts(logged_in, db_session):
    supplier = make_supplier(db_session)
    make_draft(db_session, supplier, [(make_product(db_session, supplier, stock=1), 5)])
    db_session.commit()
    html = logged_in.get("/").get_data(as_text=True)
    stock_link = re.search(r'<a [^>]*href="/"[^>]*>', html).group(0)
    assert 'aria-current="page"' in stock_link
    assert 'data-nav-count="orders">1<' in html
    orders_html = logged_in.get("/orders").get_data(as_text=True)
    assert 'aria-current="page"' not in re.search(r'<a [^>]*href="/"[^>]*>', orders_html).group(0)


def test_no_draft_count_without_drafts(logged_in, db_session):
    assert "data-nav-count" not in logged_in.get("/").get_data(as_text=True)


def test_signed_out_pages_have_no_sidebar(client):
    html = client.get("/login").get_data(as_text=True)
    assert "app-sidebar" not in html
    assert re.search(r"<title>[^<]+ - RestockR</title>", html)


def test_table_scroll_contains_hidden_labels():
    """Bootstrap's visually-hidden text is position:absolute. Inside a table that scrolls sideways it must be
    held by the scroll box, or on a phone it stretches the whole page past the screen edge."""
    import re
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "app/restock/static/css/app.css").read_text(encoding="utf-8")
    rule = re.search(r"\.table-scroll\s*\{([^}]*)\}", css)
    assert rule and re.search(r"position:\s*relative", rule.group(1)), ".table-scroll needs position: relative"


FONTS = ("inter-latin-wght-normal.woff2", "space-grotesk-latin-wght-normal.woff2")


def test_fonts_are_self_hosted(client):
    """Inter (text) and Space Grotesk (headings) come from this site: the CSP blocks font hosts."""
    import re

    css = client.get("/static/css/app.css").get_data(as_text=True)
    assert not re.search(r"url\(\s*['\"]?(https?:)?//", css), "app.css must not load anything from another host"
    for name in FONTS:
        assert f'url("../vendor/fonts/{name}")' in css
        response = client.get(f"/static/vendor/fonts/{name}")
        assert response.status_code == 200
        assert response.data[:4] == b"wOF2"
    assert '"Inter"' in css and '"Space Grotesk"' in css
    for licence in ("OFL-Inter.txt", "OFL-SpaceGrotesk.txt"):
        assert client.get(f"/static/vendor/fonts/{licence}").status_code == 200

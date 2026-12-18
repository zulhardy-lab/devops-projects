"""The in-app guide at /help."""
import re

from tests.helpers import make_draft, make_product, make_supplier

SECTIONS = ["The ordering cycle", "Your first two minutes", "What the words mean", "Order statuses",
            "Everyday tasks", "Good to know"]


def test_help_needs_login(client):
    response = client.get("/help")
    assert response.status_code == 302
    assert response.headers["Location"] == "/login?next=%2Fhelp"


def test_help_page_sections(logged_in):
    response = logged_in.get("/help")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    for title in SECTIONS:
        assert f">{title}</h2>" in html
    assert 'href="/mailpit"' in html
    assert "<title>Guide - RestockR</title>" in html


def test_help_linked_from_layout(logged_in, db_session):
    html = logged_in.get("/").get_data(as_text=True)
    assert html.count('href="/help"') == 2  # sidebar and the ? button
    assert 'aria-label="Help: how to use RestockR"' in html
    help_html = logged_in.get("/help").get_data(as_text=True)
    assert 'aria-current="page"' in re.search(r'<a [^>]*href="/help"[^>]*>', help_html).group(0)


def _bold(html):
    return set(re.findall(r"<b>([^<]+)</b>", html))


def test_help_names_real_buttons(logged_in, db_session):
    supplier = make_supplier(db_session)
    product = make_product(db_session, supplier, stock=1)
    draft = make_draft(db_session, supplier, [(product, 5)])
    sent = make_draft(db_session, supplier, [(product, 2)])
    sent.status = "sent"
    db_session.commit()
    named = _bold(logged_in.get("/help").get_data(as_text=True))
    pages = {
        "/": ["Run check now", "Simulate a day of sales", "Record stock change", "Import stock count"],
        f"/orders/{draft.id}": ["Approve and send", "Reject"],
        f"/orders/{sent.id}": ["Mark received"],
        "/demo": ["Reset demo data"],
        "/stock/change": ["Waste (thrown away)"],
        "/spending": ["Spending", "3 months"],
    }
    for path, buttons in pages.items():
        page = logged_in.get(path).get_data(as_text=True)
        for button in buttons:
            assert button in named, f"guide does not name {button!r}"
            assert button in page, f"{path} has no {button!r}"

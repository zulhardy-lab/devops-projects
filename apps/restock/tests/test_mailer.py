import smtplib
from datetime import date
from decimal import Decimal

import pytest

from restock.services import mailer
from restock.services.mailer import Email, MailError, deliver, format_money, render_po_email
from tests.helpers import make_draft, make_product, make_supplier


def test_format_money():
    assert format_money(Decimal("1234.5")) == "S$1,234.50"
    assert format_money(Decimal("0")) == "S$0.00"
    assert format_money(Decimal("12.5"), "$") == "$12.50"


def test_email_lists_lines_total_and_delivery_date(db_session):
    supplier = make_supplier(db_session, lead_time_days=3)
    beans = make_product(db_session, supplier, sku="CB-1KG", unit_cost=Decimal("12.50"), name="Coffee <beans>")
    milk = make_product(db_session, supplier, sku="MK-1L", unit_cost=Decimal("3.20"))
    po = make_draft(db_session, supplier, [(beans, 100), (milk, 10)])

    email = render_po_email(po, date(2026, 12, 12))

    assert email.to == supplier.email
    assert email.subject == f"Purchase order {po.number}"
    for part in (po.number, supplier.name, "CB-1KG", "MK-1L", "S$12.50", "S$1,250.00", "S$32.00", "S$1,282.00"):
        assert part in email.text
        assert part in email.html
    assert "15 Dec 2026" in email.text
    assert "15 Dec 2026" in email.html
    assert "Coffee &lt;beans&gt;" in email.html
    assert "<beans>" not in email.html


def test_deliver_sends_text_and_html(monkeypatch, app):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            self.args = (host, port, timeout)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def send_message(self, message):
            sent.append((self.args, message))

    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    with app.app_context():
        deliver(Email(to="a@b.example", subject="Hi", text="plain", html="<p>rich</p>"))

    (args, message), = sent
    assert args == ("localhost", 1025, 5)
    assert message["From"] == mailer.SENDER and message["To"] == "a@b.example" and message["Subject"] == "Hi"
    assert message.get_body(("plain",)).get_content().strip() == "plain"
    assert "<p>rich</p>" in message.get_body(("html",)).get_content()


@pytest.mark.parametrize("error, reason", [
    (ConnectionRefusedError("refused"), "Could not reach the mail server"),
    (smtplib.SMTPRecipientsRefused({}), "The mail server rejected the message"),
])
def test_deliver_wraps_connection_errors(app, monkeypatch, error, reason):
    def boom(*args, **kwargs):
        raise error

    monkeypatch.setattr(mailer.smtplib, "SMTP", boom)
    with app.app_context(), pytest.raises(MailError) as caught:
        deliver(Email(to="a@b.example", subject="Secret subject", text="secret body", html="<p>secret body</p>"))
    assert reason in str(caught.value)
    assert "secret body" not in str(caught.value)

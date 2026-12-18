"""Rendering and sending the purchase order email (plain SMTP, no login, no TLS)."""
import smtplib
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from email.message import EmailMessage

from flask import current_app

from restock.models import PurchaseOrder

SENDER = "RestockR <orders@restock.example>"
SHOP_NAME = "Tanjong Caf\u00e9"
SMTP_TIMEOUT_SECONDS = 5


class MailError(Exception):
    """Sending failed; the message is a short reason that is safe to show to the manager."""


@dataclass
class Email:
    to: str
    subject: str
    text: str
    html: str


def format_money(amount: Decimal, prefix: str = "S$") -> str:
    return f"{prefix}{amount:,.2f}"


def format_date(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def _render(name: str, context: dict) -> str:
    # Straight from the Jinja environment (autoescape still applies to .html): the email is rendered by
    # the scheduler and by tests too, where there is no request for the page context processors to read.
    return current_app.jinja_env.get_template(name).render(**context)


def render_po_email(po: PurchaseOrder, today: date) -> Email:
    prefix = current_app.config["CURRENCY_PREFIX"]
    context = {
        "shop_name": SHOP_NAME,
        "po": po,
        "supplier": po.supplier,
        "today": format_date(today),
        "expected": format_date(today + timedelta(days=po.supplier.lead_time_days)),
        "lines": [
            {
                "sku": line.product.sku,
                "name": line.product.name,
                "unit": line.product.unit,
                "quantity": line.quantity,
                "unit_cost": format_money(line.unit_cost, prefix),
                "total": format_money(line.quantity * line.unit_cost, prefix),
            }
            for line in po.lines
        ],
        "total": format_money(po.total, prefix),
    }
    return Email(
        to=po.supplier.email,
        subject=f"Purchase order {po.number}",
        text=_render("email/po.txt", context),
        html=_render("email/po.html", context),
    )


def deliver(email: Email) -> None:
    message = EmailMessage()
    message["From"] = SENDER
    message["To"] = email.to
    message["Subject"] = email.subject
    message.set_content(email.text)
    message.add_alternative(email.html, subtype="html")
    try:
        with smtplib.SMTP(current_app.config["SMTP_HOST"], current_app.config["SMTP_PORT"],
                          timeout=SMTP_TIMEOUT_SECONDS) as smtp:
            smtp.send_message(message)
    except smtplib.SMTPException as exc:  # first: SMTPException is itself an OSError
        raise MailError(f"The mail server rejected the message ({type(exc).__name__})") from None
    except OSError as exc:
        raise MailError(f"Could not reach the mail server ({exc.strerror or type(exc).__name__})") from None

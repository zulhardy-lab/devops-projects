from flask import render_template, request

from restock.blueprints.spending import bp
from restock.services.periods import PERIODS, Span, day_month, local_today
from restock.services.spending import breakdown, summary

LABELS = {"week": "This week", "month": "This month", "quarter": "3 months"}


def _change_text(change: int | None, period: str) -> str:
    """How a tile compares with the same days of the last period ("week" or "month"). Without spend by then it
    says so: later days of that period, not compared yet, may well have some."""
    if change is None:
        return f"no spend by this day last {period}"
    if change == 0:
        return f"about the same as last {period}"
    return f"{'+' if change > 0 else '\u2212'}{abs(change):,}% vs last {period}"


def _span_text(span: Span) -> str:
    if span.first == span.last:
        return day_month(span.first)
    return f"{day_month(span.first)} to {day_month(span.last)}"


@bp.get("")
def index():
    key = request.args.get("period")
    key = key if key in PERIODS else "month"
    today = local_today()
    figures, detail = summary(today), breakdown(key, today)
    return render_template(
        "spending/index.html",
        figures=figures,
        week_text=_change_text(figures.week_change, "week"),
        month_text=_change_text(figures.month_change, "month"),
        detail=detail,
        period=key,
        periods=[(name, LABELS[name]) for name in PERIODS],
        period_text=f"{LABELS[key]}, {_span_text(detail.span)}",
    )

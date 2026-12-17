"""Number and date wording shared by the briefing and its report."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
INDIAN_HINTS = {"₹", "inr", "rs", "rs.", "rupees"}


def default_style(currency):
    return "indian" if (currency or "").strip().casefold() in INDIAN_HINTS else "international"


def to_decimal(value, places=2):
    if isinstance(value, Fraction):
        value = Decimal(value.numerator) / Decimal(value.denominator)
    return Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)


def group_digits(digits, style):
    if len(digits) <= 3:
        return digits
    if style == "indian":
        head, tail = digits[:-3], digits[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        return ",".join(parts + [tail])
    out = []
    while len(digits) > 3:
        out.insert(0, digits[-3:])
        digits = digits[:-3]
    return ",".join([digits] + out)


def number_text(value, places=2, style="international"):
    q = to_decimal(value, places)
    sign = "-" if q < 0 else ""
    whole, _, frac = format(abs(q), "f").partition(".")
    text = group_digits(whole, style)
    return f"{sign}{text}.{frac}" if frac else f"{sign}{text}"


def money(value, currency="", places=2, style="international"):
    text = number_text(value, places, style)
    cur = (currency or "").strip()
    if not cur:
        return text
    sign, body = ("-", text[1:]) if text.startswith("-") else ("", text)
    return f"{sign}{cur}{body}" if len(cur) == 1 else f"{sign}{cur} {body}"


def percent(value, places=1):
    return f"{number_text(value, places)}%"


def month_label(d):
    return f"{MONTHS[d.month - 1]} {d.year}"


def day_label(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def period_label(start, granularity):
    return month_label(start) if granularity == "month" else f"week of {day_label(start)}"


def period_start(d, granularity):
    if granularity == "month":
        return date(d.year, d.month, 1)
    return date.fromordinal(d.toordinal() - d.weekday())


def period_end(start, granularity):
    if granularity == "month":
        nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
        return date.fromordinal(nxt.toordinal() - 1)
    return date.fromordinal(start.toordinal() + 6)

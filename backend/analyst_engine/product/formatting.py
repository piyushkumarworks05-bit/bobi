"""Display strings for business numbers. The frontend shows these exactly as sent."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

SYMBOLS = {"INR": "₹", "USD": "$", "EUR": "€", "NONE": ""}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def _q(value, places):
    return Decimal(value).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def group_indian(integer_text):
    head, tail = integer_text[:-3], integer_text[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join([*parts, tail]) if parts else tail


def group_western(integer_text):
    return f"{int(integer_text):,}"


def count(value, currency="INR"):
    """A whole number with thousands separators: 2,427 (Indian grouping for INR)."""
    text = str(int(_q(value, 0)))
    sign = "-" if text.startswith("-") else ""
    digits = text.lstrip("-")
    return sign + (group_indian(digits) if currency in ("INR", "NONE") else group_western(digits))


def plain(value, places=2, currency="INR"):
    """An exact-looking number for effects: -4,337,343.45 style, sign kept."""
    v = _q(value, places)
    sign = "-" if v < 0 else ""
    integer, _, frac = format(abs(v), "f").partition(".")
    grouped = group_western(integer)
    frac = frac.rstrip("0")
    return f"{sign}{grouped}{'.' + frac if frac else ''}"


def money(value, currency="INR"):
    """Compact money: ₹1.24 Cr, ₹8.53 L, ₹5,722 · $1.2M, $84.5K, $950."""
    v = Decimal(value)
    symbol = SYMBOLS.get(currency, "")
    sign = "-" if v < 0 else ""
    a = abs(v)
    if currency in ("INR", "NONE"):
        if a >= Decimal("10000000"):
            return f"{sign}{symbol}{_q(a / Decimal('10000000'), 2)} Cr"
        if a >= Decimal("100000"):
            return f"{sign}{symbol}{_q(a / Decimal('100000'), 2)} L"
        return f"{sign}{symbol}{count(a, 'INR')}"
    if a >= Decimal("1000000"):
        return f"{sign}{symbol}{_q(a / Decimal('1000000'), 2)}M"
    if a >= Decimal("10000"):
        return f"{sign}{symbol}{_q(a / Decimal('1000'), 1)}K"
    return f"{sign}{symbol}{count(a, currency)}"


def percent(value, places=1, signed=False):
    v = _q(Decimal(value) * 100, places)
    text = f"{format(abs(v), 'f')}%"
    if signed:
        return ("+" if v > 0 else "-" if v < 0 else "±") + text
    return ("-" if v < 0 else "") + text


def month_label(key):
    """'2026-09' -> 'Sep 2026'."""
    year, month = key.split("-")
    return f"{MONTHS[int(month) - 1]} {year}"


def month_key(d: date):
    return f"{d.year:04d}-{d.month:02d}"


def chart_number(value):
    """Raw numbers for plotting only."""
    return float(_q(value, 2))

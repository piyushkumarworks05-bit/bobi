"""Exact base-ten arithmetic; never binary floats for stored numeric results."""

import re
from decimal import Decimal, InvalidOperation, localcontext

from .errors import EngineError

NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")


def number(value: str) -> Decimal:
    if not isinstance(value, str) or len(value) > 1000 or not NUMBER.fullmatch(value):
        raise EngineError(f"Not an unambiguous base-ten number: {str(value)[:80]!r}")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise EngineError("Numeric value exceeds the supported decimal range.") from exc
    if not result.is_finite() or abs(result.adjusted()) > 1000:
        raise EngineError("Numeric exponent exceeds the supported exact-arithmetic range.")
    return result


def precision(values):
    if not values:
        return 50
    return max(
        50,
        max(v.adjusted() for v in values)
        - min(v.as_tuple().exponent for v in values)
        + len(str(len(values)))
        + 10,
    )


def exact_sum(values):
    values = list(values)
    with localcontext() as ctx:
        ctx.prec = precision(values)
        return sum(values, Decimal(0))


def multiply(a, b):
    with localcontext() as ctx:
        ctx.prec = max(50, len(a.as_tuple().digits) + len(b.as_tuple().digits) + 10)
        return a * b


def render(value: Decimal):
    return format(value, "f")

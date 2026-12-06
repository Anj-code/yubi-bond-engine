"""Decimal context control.

Decimal contexts are thread-local and inherit whatever the caller (or another library) set.
Every public engine function therefore runs inside a *fully specified* context (precision,
rounding, exponent range, traps), so results depend only on the inputs: not on the thread,
not on a caller's rounding mode, not on trap settings.
"""
from __future__ import annotations

from decimal import (Context, Decimal, DivisionByZero, InvalidOperation, Overflow, ROUND_HALF_EVEN,
                     localcontext)
from functools import wraps

PRECISION = 40
BASE_CONTEXT = Context(prec=PRECISION, rounding=ROUND_HALF_EVEN, Emin=-999999, Emax=999999,
                       capitals=1, clamp=0, flags=[], traps=[InvalidOperation, DivisionByZero, Overflow])


def high_precision(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        with localcontext(BASE_CONTEXT):
            return fn(*args, **kwargs)

    return wrapper


def to_places(value: Decimal, places: int) -> str:
    """Round for *display only* (banker's rounding), returned as a plain string."""
    with localcontext(BASE_CONTEXT):
        q = Decimal(1).scaleb(-places)
        return format(value.quantize(q), "f")

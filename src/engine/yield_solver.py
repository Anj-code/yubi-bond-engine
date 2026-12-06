"""Yield-to-maturity from a quoted price (what a desk actually receives).

Safeguarded Newton: price is strictly decreasing in yield, so a bracket [lo, hi] always
contains the root; a Newton step that leaves the bracket falls back to bisection.
"""
from __future__ import annotations

from decimal import Decimal

from src.engine.cashflows import generate_cashflows
from src.engine.context import high_precision
from src.engine.pricing import accrued_interest, price_and_slope
from src.engine.schedule import build_schedule
from src.errors import BondValidationError
from src.models.bond import Bond

MIN_YIELD = Decimal("-0.5")
MAX_YIELD = Decimal(10)


@high_precision
def solve_yield(bond: Bond, price: Decimal, price_type: str = "clean", tol: Decimal = Decimal("1e-20"),
                max_iter: int = 200) -> Decimal:
    """Nominal yield (compounded at the coupon frequency) reproducing `price`. `bond.market_yield` is ignored."""
    if price_type not in ("clean", "dirty"):
        raise ValueError("price_type must be 'clean' or 'dirty'")
    if not price.is_finite() or price <= 0:
        raise BondValidationError("Invalid price", [{"field": "price", "message": "must be a positive finite number"}])
    schedule = build_schedule(bond)
    flows = generate_cashflows(bond, schedule)
    target = price + accrued_interest(bond, schedule) if price_type == "clean" else price
    m = bond.frequency
    lo, hi = MIN_YIELD, MAX_YIELD
    if price_and_slope(flows, lo, m)[0] < target or price_and_slope(flows, hi, m)[0] > target:
        raise BondValidationError(
            "Price outside the solvable yield range",
            [{"field": "price", "message": f"no yield in [{MIN_YIELD}, {MAX_YIELD}] reproduces this price"}])
    y = min(max(bond.coupon_rate, Decimal("0.01")), Decimal(1))
    for _ in range(max_iter):
        p, slope = price_and_slope(flows, y, m)
        err = p - target
        if err > 0:
            lo = y
        else:
            hi = y
        y_new = y - err / slope if slope != 0 else (lo + hi) / 2
        if not lo < y_new < hi:
            y_new = (lo + hi) / 2
        if abs(y_new - y) < tol:
            return y_new
        y = y_new
    return y

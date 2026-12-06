"""Independent reference pricer used to cross-check the engine.

It shares NO discounting code with src/: direct Decimal powers at 60 digits (not ln/exp, not the
incremental-multiply fast path), the fraction w computed from plain date arithmetic, and its own
30/360 day-count formulas. Only the (separately tested) coupon-date generator is reused.
"""
from decimal import Decimal as D, localcontext
from fractions import Fraction

from src.engine.schedule import coupon_dates
from src.models.bond import DayCount as DC


def _d360(a, b, eu):
    d1, d2 = a.day, b.day
    if eu:
        d1, d2 = min(d1, 30), min(d2, 30)
    else:
        feb = lambda x: x.month == 2 and (x.day == 29 or (x.day == 28 and x.year % 4 != 0))
        if feb(a) and feb(b):
            d2 = 30
        if feb(a):
            d1 = 30
        if d2 == 31 and d1 >= 30:
            d2 = 30
        if d1 == 31:
            d1 = 30
    return 360 * (b.year - a.year) + 30 * (b.month - a.month) + (d2 - d1)


def _measure(a, b, dc):
    if dc is DC.THIRTY_360_US:
        return Fraction(_d360(a, b, False))
    if dc is DC.THIRTY_E_360:
        return Fraction(_d360(a, b, True))
    return Fraction((b - a).days)        # ACT/365F, ACT/360 and ICMA: ratios of actual days


def ref_dirty_and_accrued(b):
    """Coupon bonds under ACT/365F, ACT/360, 30/360 US, 30E/360, ACT/ACT ICMA."""
    dates = coupon_dates(b.issue_date, b.maturity_date, b.frequency, b.end_of_month)
    prev = max(d for d in dates if d <= b.settlement_date)
    nxt = min(d for d in dates if d > b.settlement_date)
    frac_elapsed = _measure(prev, b.settlement_date, b.day_count) / _measure(prev, nxt, b.day_count)
    w = 1 - frac_elapsed
    with localcontext() as c:
        c.prec = 60
        m = D(b.frequency)
        base = 1 + b.market_yield / m
        coupon = b.face_value * b.coupon_rate / m
        pay = [d for d in dates if d > b.settlement_date]
        w_d = D(w.numerator) / D(w.denominator)
        dirty = sum(((coupon + (b.face_value if d == b.maturity_date else 0)) / base ** (w_d + k)
                     for k, d in enumerate(pay)), D(0))
        if b.day_count is DC.ACT_ACT_ICMA:
            accrued = coupon * D(frac_elapsed.numerator) / D(frac_elapsed.denominator)
        else:
            basis = {DC.ACT_365F: 365, DC.ACT_360: 360}.get(b.day_count, 360)
            days = _measure(prev, b.settlement_date, b.day_count)
            accrued = b.face_value * b.coupon_rate * D(days.numerator) / D(days.denominator) / basis
        return dirty, accrued

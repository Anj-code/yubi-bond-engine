"""Undiscounted cash-flow generation. Discounting lives in pricing.py.

Timing follows the street (ICMA / "w + k periods") convention: with w the fraction of the
current coupon period that remains after settlement, the k-th remaining coupon (k = 0, 1, ...)
is discounted over  w + k  coupon periods. This makes a bond whose coupon equals its yield
price at exactly par on every coupon date, for every day-count convention.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from src.engine.context import high_precision
from src.engine.day_count import period_measure, year_fraction
from src.engine.schedule import Schedule
from src.models.bond import Bond, DayCount


@dataclass(frozen=True)
class CashFlow:
    payment_date: date
    coupon: Decimal
    principal: Decimal
    total: Decimal
    year_fraction: Decimal                       # periods / frequency: time used for discounting
    periods: Decimal = Decimal(0)                # coupon periods from settlement (w + k)
    discount_factor: Decimal | None = None
    present_value: Decimal | None = None


@high_precision
def coupon_amount(bond: Bond) -> Decimal:
    return bond.face_value * bond.coupon_rate / Decimal(bond.frequency)


@high_precision
def elapsed_fraction(bond: Bond, schedule: Schedule) -> Decimal:
    """Share of the current coupon period elapsed at settlement, in [0, 1)."""
    num = period_measure(schedule.previous_coupon, bond.settlement_date, bond.day_count)
    den = period_measure(schedule.previous_coupon, schedule.next_coupon, bond.day_count)
    return num / den


@high_precision
def generate_cashflows(bond: Bond, schedule: Schedule) -> list[CashFlow]:
    m = Decimal(bond.frequency)
    coupon = coupon_amount(bond)
    if bond.coupon_rate == Decimal(0):
        # Zero-coupon: one flow, no coupon period to count. Time is the day-count year fraction
        # (ICMA is period-based, so ISDA actual/actual is used for the single span).
        dc = DayCount.ACT_ACT_ISDA if bond.day_count is DayCount.ACT_ACT_ICMA else bond.day_count
        t = year_fraction(bond.settlement_date, bond.maturity_date, dc)
        return [CashFlow(bond.maturity_date, Decimal(0), bond.face_value, bond.face_value, t, m * t)]
    w = Decimal(1) - elapsed_fraction(bond, schedule)
    flows = []
    for k, pay in enumerate(schedule.payment_dates):
        principal = bond.face_value if pay == bond.maturity_date else Decimal(0)
        periods = w + k
        flows.append(CashFlow(pay, coupon, principal, coupon + principal, periods / m, periods))
    return flows

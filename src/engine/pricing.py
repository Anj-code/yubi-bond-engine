"""Discounted cash-flow valuation.

Discounting: PV = CF / (1 + y/m) ** (w + k)   (street / ICMA convention, see cashflows.py).
A bond with coupon == yield therefore prices at exactly par on a coupon date under every
day-count convention. Zero-coupon bonds use (1 + y/m) ** (m * t), t = day-count year fraction.

Accrued interest (convention default; override with Bond.accrual_method):
  * ACT/ACT ICMA          -> coupon * days(prev, settle) / days(prev, next)
  * every other convention -> face * rate * dcf(prev, settle)    (e.g. face*rate*days/365 for ACT/365F)
Clean = dirty - accrued.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal

from src.engine.cashflows import CashFlow, coupon_amount, elapsed_fraction, generate_cashflows
from src.engine.context import high_precision
from src.engine.day_count import year_fraction
from src.engine.schedule import Schedule, build_schedule
from src.errors import BondValidationError
from src.models.bond import AccrualMethod, Bond, DayCount

_STEP_TOL = Decimal("1e-30")


@dataclass(frozen=True)
class PricingResult:
    dirty_price: Decimal
    accrued_interest: Decimal
    clean_price: Decimal
    cashflows: list[CashFlow]
    schedule: Schedule


@high_precision
def discount_factor(y: Decimal, m: int, t: Decimal) -> Decimal:
    """Reference implementation: one direct Decimal power."""
    return Decimal(1) / ((Decimal(1) + y / Decimal(m)) ** (Decimal(m) * t))


@high_precision
def discount_factors(y: Decimal, m: int, times: list[Decimal]) -> list[Decimal]:
    """(1+y/m)^-(m t) for many t at one yield: ln computed once, then exp per flow."""
    ln_base = (Decimal(1) + y / Decimal(m)).ln()
    mm = Decimal(m)
    return [(-(mm * t) * ln_base).exp() for t in times]


@high_precision
def period_discount_factors(y: Decimal, m: int, periods: list[Decimal]) -> list[Decimal]:
    """(1+y/m)^-p for each p. Consecutive flows one period apart reuse the previous factor
    (one multiplication by 1/(1+y/m)); anything else costs one exp. Agreement with the direct
    power is asserted to 1e-30 in tests, including 1,200-flow schedules."""
    base = Decimal(1) + y / Decimal(m)
    ln_base, v = base.ln(), Decimal(1) / base
    out: list[Decimal] = []
    prev_p = df = None
    for p in periods:
        if df is not None and abs(p - prev_p - 1) < _STEP_TOL:
            df = df * v
        else:
            df = (-p * ln_base).exp()
        out.append(df)
        prev_p = p
    return out


def _dfs(flows: list[CashFlow], y: Decimal, m: int) -> list[Decimal]:
    return period_discount_factors(y, m, [cf.periods for cf in flows])


@high_precision
def dirty_from_flows(flows: list[CashFlow], y: Decimal, m: int) -> Decimal:
    return sum((cf.total * df for cf, df in zip(flows, _dfs(flows, y, m))), Decimal(0))


@high_precision
def price_and_slope(flows: list[CashFlow], y: Decimal, m: int) -> tuple[Decimal, Decimal]:
    """Dirty price and dP/dy at yield y (used by the yield solver)."""
    base = Decimal(1) + y / Decimal(m)
    dfs = _dfs(flows, y, m)
    price = sum((cf.total * df for cf, df in zip(flows, dfs)), Decimal(0))
    slope = -sum((cf.total * cf.year_fraction * df for cf, df in zip(flows, dfs)), Decimal(0)) / base
    return price, slope


@high_precision
def discount_flows(flows: list[CashFlow], y: Decimal, m: int) -> list[CashFlow]:
    return [replace(cf, discount_factor=df, present_value=cf.total * df)
            for cf, df in zip(flows, _dfs(flows, y, m))]


def default_accrual_method(day_count: DayCount) -> AccrualMethod:
    return AccrualMethod.PERIOD_RATIO if day_count is DayCount.ACT_ACT_ICMA else AccrualMethod.DAY_COUNT


@high_precision
def accrued_interest(bond: Bond, schedule: Schedule) -> Decimal:
    if bond.coupon_rate == Decimal(0):
        return Decimal(0)
    method = bond.accrual_method or default_accrual_method(bond.day_count)
    if method is AccrualMethod.PERIOD_RATIO:
        return coupon_amount(bond) * elapsed_fraction(bond, schedule)
    if bond.day_count is DayCount.ACT_ACT_ICMA:
        raise BondValidationError("ACT/ACT ICMA accrues by period ratio only",
                                  [{"field": "accrual_method", "message": "use PERIOD_RATIO with ACT/ACT ICMA"}])
    return bond.face_value * bond.coupon_rate * year_fraction(schedule.previous_coupon, bond.settlement_date,
                                                              bond.day_count)


@high_precision
def price_bond(bond: Bond) -> PricingResult:
    schedule = build_schedule(bond)
    flows = discount_flows(generate_cashflows(bond, schedule), bond.market_yield, bond.frequency)
    dirty = sum((cf.present_value for cf in flows), Decimal(0))
    accrued = accrued_interest(bond, schedule)
    return PricingResult(dirty, accrued, dirty - accrued, flows, schedule)

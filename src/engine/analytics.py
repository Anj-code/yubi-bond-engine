"""Duration, convexity and yield sensitivity.

Definitions for a nominal yield y compounded m times a year, with cash flow CF_i
at year fraction t_i and PV_i = CF_i / (1+y/m)^(m t_i):

  Macaulay  = sum(t_i * PV_i) / P
  Modified  = Macaulay / (1 + y/m)
  Convexity = sum(PV_i * t_i * (t_i + 1/m)) / (P * (1 + y/m)^2)      [d2P/dy2 / P]
  DV01      = Modified * P / 10000   (positive: price LOSS per +1bp rise in yield,
              in the bond's denomination currency, for the face value supplied)
  Yield elasticity of price = (dP/P)/(dy/y) = -Modified * y

Here t_i = (w + k)/m is the street-convention time used for discounting (see cashflows.py).

All are computed on the dirty price P, which is the quantity that discounting
actually moves.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from src.engine.cashflows import generate_cashflows
from src.engine.context import high_precision
from src.engine.pricing import accrued_interest, dirty_from_flows, discount_flows
from src.engine.schedule import build_schedule
from src.models.bond import Bond

DEFAULT_SHOCKS_BPS = list(range(-300, 301, 50))


@dataclass(frozen=True)
class SensitivityPoint:
    shock_bps: int
    yield_: Decimal
    dirty_price: Decimal
    clean_price: Decimal
    pct_change: Decimal
    approx_dirty_price: Decimal      # duration + convexity approximation


@dataclass(frozen=True)
class AnalyticsResult:
    dirty_price: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    yield_elasticity: Decimal
    sensitivity: list[SensitivityPoint]
    skipped_shocks_bps: list[int]    # shocks whose shifted yield makes 1 + y/m <= 0


@high_precision
def compute_analytics(bond: Bond, shocks_bps: list[int] | None = None) -> AnalyticsResult:
    m = Decimal(bond.frequency)
    y = bond.market_yield
    schedule = build_schedule(bond)
    flows = discount_flows(generate_cashflows(bond, schedule), y, bond.frequency)
    accrued = accrued_interest(bond, schedule)

    dirty = sum((cf.present_value for cf in flows), Decimal(0))
    macaulay = sum((cf.year_fraction * cf.present_value for cf in flows), Decimal(0)) / dirty
    base = Decimal(1) + y / m
    modified = macaulay / base
    convexity = sum(
        (cf.present_value * cf.year_fraction * (cf.year_fraction + 1 / m) for cf in flows),
        Decimal(0),
    ) / (dirty * base * base)

    points = []
    skipped = []
    for s in sorted(set(DEFAULT_SHOCKS_BPS if shocks_bps is None else shocks_bps)):
        dy = Decimal(s) / Decimal(10000)
        y2 = y + dy
        if Decimal(1) + y2 / m <= 0:
            skipped.append(s)  # reported to the caller, never silently dropped
            continue
        p2 = dirty_from_flows(flows, y2, bond.frequency)
        approx = dirty * (1 - modified * dy + convexity * dy * dy / 2)
        points.append(SensitivityPoint(s, y2, p2, p2 - accrued, (p2 / dirty - 1) * 100, approx))

    return AnalyticsResult(dirty, macaulay, modified, convexity, modified * dirty / Decimal(10000),
                           -modified * y, points, skipped)


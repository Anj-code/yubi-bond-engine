"""Constant-elasticity demand model: Q = Q0 * (P / P0) ** (-epsilon).

Deliberately independent of bond valuation: it takes plain numbers only. It is a
what-if illustration of a *stated* elasticity, not a forecast of real market demand.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, Overflow, Underflow, localcontext

from src.engine.context import high_precision

DEFAULT_PRICE_CHANGES_PCT = [Decimal(x) for x in (-20, -15, -10, -5, 0, 5, 10, 15, 20)]
DISCLAIMER = (
    "Illustrative constant-elasticity model using the elasticity you supply. "
    "It does not predict real market demand without actual market data."
)


@dataclass(frozen=True)
class DemandPoint:
    price_change_pct: Decimal
    price: Decimal
    demand: Decimal
    demand_change_pct: Decimal
    revenue: Decimal


@high_precision
def demand_at_price(q0: Decimal, p0: Decimal, eps: Decimal, price: Decimal) -> Decimal:
    if not all(x.is_finite() for x in (q0, p0, eps, price)):
        raise ValueError("inputs must be finite numbers")
    if p0 <= 0 or price <= 0 or q0 < 0 or eps < 0:
        raise ValueError("P0 and P must be positive, Q0 non-negative, elasticity non-negative")
    try:
        with localcontext() as ctx:
            ctx.traps[Underflow] = True
            ctx.traps[Overflow] = True
            return q0 * (price / p0) ** (-eps)
    except (Underflow, Overflow) as exc:
        raise ValueError("demand is outside the representable numeric range") from exc


@high_precision
def _point(q0, p0, eps, price) -> DemandPoint:
    q = demand_at_price(q0, p0, eps, price)
    return DemandPoint((price / p0 - 1) * 100, price, q, (q / q0 - 1) * 100, price * q)


@high_precision
def demand_curve(q0: Decimal, p0: Decimal, eps: Decimal,
                 price_changes_pct: list[Decimal] | None = None) -> list[DemandPoint]:
    changes = DEFAULT_PRICE_CHANGES_PCT if price_changes_pct is None else price_changes_pct
    return [_point(q0, p0, eps, p0 * (1 + c / 100)) for c in sorted(set(changes))]


def demand_at(q0: Decimal, p0: Decimal, eps: Decimal, price: Decimal) -> DemandPoint:
    return _point(q0, p0, eps, price)


def classify(eps: Decimal) -> str:
    if eps == 0:
        return "perfectly inelastic"
    if eps < 1:
        return "inelastic (revenue rises with price)"
    if eps == 1:
        return "unit elastic (revenue constant)"
    return "elastic (revenue falls as price rises)"


# ---- estimating epsilon from observed (price, quantity) pairs ---------------------------------
@dataclass(frozen=True)
class ElasticityEstimate:
    elasticity: Decimal          # epsilon = -slope of ln Q on ln P
    reference_price: Decimal     # geometric mean price (fit passes through it)
    reference_demand: Decimal    # fitted demand at that price
    r_squared: Decimal
    std_error: Decimal | None    # standard error of epsilon (needs n >= 3)
    n: int


@high_precision
def estimate_elasticity(prices: list[Decimal], quantities: list[Decimal]) -> ElasticityEstimate:
    """Log-log OLS:  ln Q = a - eps * ln P.  Feeds `demand_curve` with a data-driven epsilon."""
    n = len(prices)
    if n != len(quantities) or n < 3:
        raise ValueError("need at least 3 (price, quantity) observations of equal length")
    if not all(x.is_finite() and x > 0 for x in (*prices, *quantities)):
        raise ValueError("prices and quantities must be positive finite numbers")
    xs, ys = [p.ln() for p in prices], [q.ln() for q in quantities]
    xm, ym = sum(xs, Decimal(0)) / n, sum(ys, Decimal(0)) / n
    sxx = sum(((x - xm) ** 2 for x in xs), Decimal(0))
    if sxx == 0:
        raise ValueError("prices must not all be equal")
    sxy = sum(((x - xm) * (y - ym) for x, y in zip(xs, ys)), Decimal(0))
    slope = sxy / sxx
    sst = sum(((y - ym) ** 2 for y in ys), Decimal(0))
    ssr = sum(((y - (ym + slope * (x - xm))) ** 2 for x, y in zip(xs, ys)), Decimal(0))
    r2 = Decimal(1) if sst == 0 else Decimal(1) - ssr / sst
    se = (ssr / (n - 2) / sxx).sqrt()
    return ElasticityEstimate(-slope, xm.exp(), ym.exp(), r2, se, n)

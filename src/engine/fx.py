"""Reporting-currency conversion. Deliberately NOT part of valuation.

A bond is priced in its denomination currency (face value, coupons and yield are all
in that currency). This module only re-expresses finished results in another currency
using an explicit, user-supplied rate. Nothing here fetches or infers exchange rates.

Rate convention: `rate` = units of TARGET currency per 1 unit of SOURCE currency.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN

from src.engine.context import high_precision

PLACES = 6


@dataclass(frozen=True)
class FxQuote:
    source_currency: str
    target_currency: str
    rate: Decimal
    rate_source: str      # free text provenance, e.g. "RBI reference rate" or "manual"
    rate_date: date


@dataclass(frozen=True)
class ConvertedValuation:
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    dv01: Decimal | None


def _q(x: Decimal, places: int = PLACES) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)


@high_precision
def convert_valuation(clean: Decimal, dirty: Decimal, accrued: Decimal,
                      dv01: Decimal | None, quote: FxQuote) -> ConvertedValuation:
    """Convert dirty, accrued and DV01 once, then DERIVE clean = dirty - accrued.

    Converting all three independently could break dirty = clean + accrued by 1e-6
    after rounding; deriving clean preserves the identity exactly. The cost is that
    converted clean may differ from round(clean * rate) by at most one unit in the
    last place (1e-6).
    """
    d = _q(dirty * quote.rate)
    a = _q(accrued * quote.rate)
    return ConvertedValuation(d - a, d, a, None if dv01 is None else _q(dv01 * quote.rate))

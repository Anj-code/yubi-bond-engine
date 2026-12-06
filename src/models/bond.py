"""Domain model: pure stdlib, no web or Pydantic dependency."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum


class DayCount(str, Enum):
    ACT_365F = "ACT/365F"
    ACT_360 = "ACT/360"
    THIRTY_360_US = "30/360 US"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ISDA = "ACT/ACT ISDA"
    ACT_ACT_ICMA = "ACT/ACT ICMA"


class AccrualMethod(str, Enum):
    """How accrued interest is measured between two coupon dates.

    DAY_COUNT    face * rate * dcf(prev, settle)       (market definition for 30/360, ACT/365F, ACT/360, ISDA)
    PERIOD_RATIO coupon * days(prev, settle)/days(prev, next)   (ACT/ACT ICMA definition)
    """

    DAY_COUNT = "DAY_COUNT"
    PERIOD_RATIO = "PERIOD_RATIO"


@dataclass(frozen=True)
class Bond:
    """A validated bond. Rates are decimal fractions (0.05 == 5%)."""

    face_value: Decimal
    coupon_rate: Decimal
    issue_date: date
    settlement_date: date
    maturity_date: date
    frequency: int
    market_yield: Decimal
    day_count: DayCount
    currency: str
    end_of_month: bool | None = None            # None = automatic rule (see engine/schedule.py)
    accrual_method: AccrualMethod | None = None  # None = convention default (see engine/pricing.py)

"""Day-count conventions. Pure functions, no bond knowledge."""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from src.engine.context import high_precision
from src.models.bond import DayCount


def _last_day_of_feb(d: date) -> bool:
    return d.month == 2 and d.day == calendar.monthrange(d.year, 2)[1]


def days_30_360_us(d1: date, d2: date) -> int:
    """30/360 US (Bond Basis, SIA) with the February end-of-month rules."""
    dd1, dd2 = d1.day, d2.day
    if _last_day_of_feb(d1) and _last_day_of_feb(d2):
        dd2 = 30
    if _last_day_of_feb(d1):
        dd1 = 30
    if dd2 == 31 and dd1 >= 30:
        dd2 = 30
    if dd1 == 31:
        dd1 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (dd2 - dd1)


def days_30e_360(d1: date, d2: date) -> int:
    """30E/360 (Eurobond basis): both day-of-month values are capped at 30."""
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (min(d2.day, 30) - min(d1.day, 30))


def day_count_days(start: date, end: date, convention: DayCount) -> int:
    """Day count numerator (actual days, or 30/360 days)."""
    if end < start:
        raise ValueError(f"end date {end} is before start date {start}")
    if convention is DayCount.THIRTY_360_US:
        return days_30_360_us(start, end)
    if convention is DayCount.THIRTY_E_360:
        return days_30e_360(start, end)
    return (end - start).days


@high_precision
def period_measure(start: date, end: date, convention: DayCount) -> Decimal:
    """Measure of [start, end] used ONLY as a ratio inside one coupon period.

    ACT/ACT ICMA is period-based (actual days / actual days in the period), so inside a period
    the measure is simply actual days. Every other convention uses its year fraction.
    """
    if convention is DayCount.ACT_ACT_ICMA:
        if end < start:
            raise ValueError(f"end date {end} is before start date {start}")
        return Decimal((end - start).days)
    return year_fraction(start, end, convention)


def _year_len(year: int) -> int:
    return 366 if calendar.isleap(year) else 365


@high_precision
def year_fraction(start: date, end: date, convention: DayCount) -> Decimal:
    if end < start:
        raise ValueError(f"end date {end} is before start date {start}")
    if convention is DayCount.ACT_365F:
        return Decimal((end - start).days) / Decimal(365)
    if convention is DayCount.ACT_360:
        return Decimal((end - start).days) / Decimal(360)
    if convention is DayCount.THIRTY_360_US:
        return Decimal(days_30_360_us(start, end)) / Decimal(360)
    if convention is DayCount.THIRTY_E_360:
        return Decimal(days_30e_360(start, end)) / Decimal(360)
    if convention is DayCount.ACT_ACT_ICMA:
        raise ValueError("ACT/ACT ICMA is period-based and has no standalone year fraction; "
                         "the pricer measures it per coupon period (see period_measure)")
    if convention is DayCount.ACT_ACT_ISDA:
        if start == end:
            return Decimal(0)
        if start.year == end.year:
            return Decimal((end - start).days) / Decimal(_year_len(start.year))
        first = Decimal((date(start.year + 1, 1, 1) - start).days) / Decimal(_year_len(start.year))
        last = Decimal((end - date(end.year, 1, 1)).days) / Decimal(_year_len(end.year))
        return first + Decimal(end.year - start.year - 1) + last
    raise ValueError(f"unsupported day-count convention: {convention}")

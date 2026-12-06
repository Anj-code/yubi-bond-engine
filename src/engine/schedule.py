"""Coupon schedule generation (backwards from maturity, regular periods only)."""
from __future__ import annotations

import calendar
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from src.errors import BondValidationError, UnsupportedScheduleError
from src.models.bond import Bond


MAX_COUPON_DATES = 1200      # 100 years of monthly coupons: hard bound on work per bond


def _shift(anchor: date, months: int, eom: bool) -> date:
    total = anchor.year * 12 + (anchor.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    if not 1 <= year <= 9999:
        raise UnsupportedScheduleError("coupon schedule runs outside the supported calendar range")
    target_day = 31 if eom else anchor.day
    return date(year, month, min(target_day, calendar.monthrange(year, month)[1]))


def _is_month_end(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def coupon_dates(issue: date, maturity: date, frequency: int, end_of_month: bool | None = None) -> list[date]:
    """All coupon dates ascending, from `issue` to `maturity` inclusive.

    Built backwards from maturity, stepping 12/frequency months at a time.
    Day-of-month rule (documented assumption; term sheets differ):
      * Automatic (end_of_month=None): the EOM rule applies when BOTH maturity and
        issue are the last day of their month, so every coupon date is a month-end.
        This makes 31 Jan -> 30 Apr monthly, or 31 Oct -> 30 Apr semiannual, regular.
        Otherwise the maturity day-of-month is the anchor, clamped to short months.
      * Ambiguity: a bond with 30 Apr issue and 30 Apr maturity could mean "30th of
        the month" (mid-date 30 Oct) or "month-end" (31 Oct). Automatic picks month-end;
        pass end_of_month=False to force the 30th.
    If stepping back does not land exactly on the issue date the bond has a stub
    period and is rejected, never approximated.
    """
    step = 12 // frequency
    eom = (_is_month_end(maturity) and _is_month_end(issue)) if end_of_month is None else end_of_month
    dates = [maturity]
    k = 1
    while True:
        d = _shift(maturity, -k * step, eom)
        if d == issue:
            dates.append(d)
            break
        if d < issue:
            raise UnsupportedScheduleError(
                f"irregular schedule: stepping back from maturity {maturity} in {step}-month "
                f"periods does not land on issue date {issue} (a short or long first coupon "
                "would be required). Stub periods are not supported.",
                [{
                    "field": "issue_date",
                    "message": (
                        f"Issue date {issue} does not align with the regular coupon schedule "
                        f"generated from maturity date {maturity}."
                    )
                }]
            )
        dates.append(d)
        k += 1
        if k > MAX_COUPON_DATES:
            raise UnsupportedScheduleError(
                f"schedule would exceed {MAX_COUPON_DATES} coupon dates (maximum supported tenor is 100 years)")
    dates.reverse()
    return dates


@dataclass(frozen=True)
class Schedule:
    coupon_dates: tuple[date, ...]      # includes issue date as the first element
    previous_coupon: date               # latest coupon date <= settlement
    next_coupon: date                   # earliest coupon date > settlement
    payment_dates: tuple[date, ...]     # all dates strictly after settlement


def build_schedule(bond: Bond) -> Schedule:
    if not bond.issue_date <= bond.settlement_date < bond.maturity_date:
        raise BondValidationError(
            "Settlement must satisfy issue date <= settlement < maturity",
            [{"field": "settlement_date",
              "message": f"{bond.settlement_date} is outside [{bond.issue_date}, {bond.maturity_date})"}],
        )
    if bond.coupon_rate == Decimal(0):
        # Zero-coupon: single payment at maturity; frequency only sets compounding.
        dates = [bond.issue_date, bond.maturity_date]
    else:
        dates = coupon_dates(bond.issue_date, bond.maturity_date, bond.frequency, bond.end_of_month)
    prev = dates[bisect_right(dates, bond.settlement_date) - 1]
    idx = bisect_right(dates, bond.settlement_date)
    return Schedule(
        coupon_dates=tuple(dates),
        previous_coupon=prev,
        next_coupon=dates[idx],
        payment_dates=tuple(dates[idx:]),
    )

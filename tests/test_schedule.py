from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.schedule import build_schedule, coupon_dates
from src.errors import UnsupportedScheduleError
from tests.helpers import make_bond


@pytest.mark.parametrize("freq,n", [(1, 3), (2, 6), (4, 12), (12, 36)])
def test_period_counts(freq, n):
    ds = coupon_dates(date(2024, 1, 15), date(2027, 1, 15), freq)
    assert len(ds) == n + 1
    assert ds[0] == date(2024, 1, 15) and ds[-1] == date(2027, 1, 15)
    assert len(set(ds)) == len(ds) and ds == sorted(ds)


def test_month_end_rule_feb_maturity():
    ds = coupon_dates(date(2024, 2, 29), date(2025, 2, 28), 1)
    assert ds == [date(2024, 2, 29), date(2025, 2, 28)]
    ds = coupon_dates(date(2024, 2, 29), date(2025, 2, 28), 2)
    assert ds == [date(2024, 2, 29), date(2024, 8, 31), date(2025, 2, 28)]


def test_day_31_maturity_clamps_to_month_end():
    ds = coupon_dates(date(2024, 1, 31), date(2024, 7, 31), 12)
    assert ds[1:4] == [date(2024, 2, 29), date(2024, 3, 31), date(2024, 4, 30)]


@pytest.mark.parametrize("issue,mat,freq", [
    (date(2024, 2, 1), date(2026, 1, 15), 2),   # short first coupon
    (date(2024, 1, 1), date(2026, 3, 15), 4),
    (date(2024, 1, 20), date(2026, 1, 15), 12),
])
def test_stub_periods_rejected(issue, mat, freq):
    with pytest.raises(UnsupportedScheduleError):
        coupon_dates(issue, mat, freq)


def test_previous_next_between_coupons():
    s = build_schedule(make_bond(settlement_date=date(2026, 12, 6)))
    assert s.previous_coupon == date(2026, 9, 15)
    assert s.next_coupon == date(2027, 3, 15)
    assert s.payment_dates[0] == date(2027, 3, 15) and s.payment_dates[-1] == date(2033, 3, 15)


def test_settlement_on_coupon_date_excludes_that_coupon():
    s = build_schedule(make_bond(settlement_date=date(2026, 9, 15)))
    assert s.previous_coupon == date(2026, 9, 15)
    assert date(2026, 9, 15) not in s.payment_dates
    assert s.next_coupon == date(2027, 3, 15)


def test_settlement_on_issue_date():
    s = build_schedule(make_bond(settlement_date=date(2023, 3, 15)))
    assert s.previous_coupon == date(2023, 3, 15) and len(s.payment_dates) == 20

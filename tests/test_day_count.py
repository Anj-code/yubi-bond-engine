from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.day_count import day_count_days, period_measure, year_fraction
from src.models.bond import DayCount as DC
from tests.helpers import close


def test_act365f_leap_year_has_366_days_over_365():
    assert close(year_fraction(date(2024, 1, 1), date(2025, 1, 1), DC.ACT_365F), D(366) / D(365))


def test_act360_across_leap_day():
    assert close(year_fraction(date(2024, 2, 28), date(2024, 3, 1), DC.ACT_360), D(2) / D(360))


@pytest.mark.parametrize("d1,d2,days", [
    (date(2024, 1, 31), date(2024, 3, 31), 60),   # 31st -> 30th both ends
    (date(2024, 2, 29), date(2024, 3, 31), 30),   # Feb month-end start -> day 30
    (date(2023, 2, 28), date(2023, 3, 31), 30),
    (date(2024, 2, 28), date(2024, 3, 31), 33),   # leap year: 28 Feb is not month-end
    (date(2023, 2, 28), date(2024, 2, 29), 360),  # both Feb month-ends: both -> 30
    (date(2024, 12, 31), date(2025, 1, 31), 30),  # year boundary
    (date(2024, 1, 30), date(2024, 1, 31), 0),
    (date(2024, 1, 15), date(2024, 7, 15), 180),
])
def test_30_360_us(d1, d2, days):
    assert day_count_days(d1, d2, DC.THIRTY_360_US) == days


def test_act_act_isda_full_calendar_years_are_whole():
    assert year_fraction(date(2023, 1, 1), date(2025, 1, 1), DC.ACT_ACT_ISDA) == D(2)
    assert year_fraction(date(2024, 1, 1), date(2025, 1, 1), DC.ACT_ACT_ISDA) == D(1)


def test_act_act_isda_splits_across_year_lengths():
    # 184 days of 2023 (365) + 182 days of 2024 (366)
    expected = D(184) / D(365) + D(182) / D(366)
    assert close(year_fraction(date(2023, 7, 1), date(2024, 7, 1), DC.ACT_ACT_ISDA), expected)


def test_act_act_isda_same_year_uses_that_years_length():
    assert close(year_fraction(date(2024, 1, 1), date(2024, 7, 1), DC.ACT_ACT_ISDA), D(182) / D(366))


NO_STANDALONE = [DC.ACT_ACT_ICMA]          # period-based: no year fraction without a coupon period
STANDALONE = [c for c in DC if c not in NO_STANDALONE]


def test_icma_has_no_standalone_year_fraction_but_has_a_period_measure():
    with pytest.raises(ValueError):
        year_fraction(date(2024, 1, 1), date(2024, 7, 1), DC.ACT_ACT_ICMA)
    assert period_measure(date(2024, 1, 1), date(2024, 7, 1), DC.ACT_ACT_ICMA) == 182


@pytest.mark.parametrize("d1,d2,days", [
    (date(2024, 1, 31), date(2024, 3, 31), 60), (date(2024, 2, 29), date(2024, 3, 31), 31),
    (date(2024, 1, 15), date(2024, 1, 31), 15), (date(2024, 12, 31), date(2025, 1, 31), 30),
    (date(2024, 1, 15), date(2024, 7, 15), 180),
])
def test_30e_360(d1, d2, days):
    assert day_count_days(d1, d2, DC.THIRTY_E_360) == days


@pytest.mark.parametrize("conv", STANDALONE)
def test_additivity_and_zero(conv):
    a, b, c = date(2023, 5, 17), date(2024, 2, 29), date(2025, 8, 31)
    assert year_fraction(a, a, conv) == 0
    if conv in (DC.ACT_365F, DC.ACT_360, DC.ACT_ACT_ISDA):
        assert close(year_fraction(a, b, conv) + year_fraction(b, c, conv), year_fraction(a, c, conv))


@pytest.mark.parametrize("conv", STANDALONE)
def test_reversed_dates_rejected(conv):
    with pytest.raises(ValueError):
        year_fraction(date(2024, 2, 1), date(2024, 1, 1), conv)

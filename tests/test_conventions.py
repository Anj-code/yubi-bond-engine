"""Market-convention correctness: par pricing, independent reference prices, accrual definitions."""
import itertools
from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.pricing import accrued_interest, price_bond
from src.engine.schedule import build_schedule, coupon_dates
from src.models.bond import AccrualMethod, DayCount as DC
from tests.helpers import close, make_bond
from tests.reference import ref_dirty_and_accrued

FREQS = (1, 2, 4, 12)
SCHEDULES = [(date(2020, 1, 15), date(2030, 1, 15)), (date(2019, 8, 31), date(2029, 8, 31)),
             (date(2020, 2, 29), date(2030, 2, 28))]


@pytest.mark.parametrize("dc", list(DC))
@pytest.mark.parametrize("freq", FREQS)
def test_par_bond_prices_at_par_on_every_coupon_date_for_every_convention(dc, freq):
    """coupon == yield on a coupon date => dirty == clean == face. Failed for 3 of 4 conventions before the
    street (w + k) discounting fix (ACT/360 priced at 993.39)."""
    for issue, maturity in SCHEDULES:
        for sd in coupon_dates(issue, maturity, freq)[:-1]:
            b = make_bond(day_count=dc, frequency=freq, issue_date=issue, maturity_date=maturity,
                          settlement_date=sd, coupon_rate=D("0.06"), market_yield=D("0.06"))
            r = price_bond(b)
            assert abs(r.dirty_price - 1000) < D("1e-30") and r.accrued_interest == 0, (dc, freq, sd)


@pytest.mark.parametrize("dc", [DC.ACT_365F, DC.ACT_360, DC.THIRTY_360_US, DC.THIRTY_E_360, DC.ACT_ACT_ICMA])
@pytest.mark.parametrize("freq", FREQS)
def test_engine_matches_independent_reference_pricer(dc, freq):
    for sd in (date(2022, 3, 3), date(2023, 7, 31), date(2025, 12, 31), date(2026, 2, 28)):
        for y in (D("0.002"), D("0.071"), D("0.45")):
            b = make_bond(day_count=dc, frequency=freq, issue_date=date(2020, 1, 15), maturity_date=date(2030, 1, 15),
                          settlement_date=sd, market_yield=y, coupon_rate=D("0.0333"))
            r = price_bond(b)
            dirty, accrued = ref_dirty_and_accrued(b)
            assert abs(r.dirty_price - dirty) < D("1e-25"), (dc, freq, sd, y)
            assert abs(r.accrued_interest - accrued) < D("1e-25"), (dc, freq, sd, y)


def test_accrued_act_365f_is_face_rate_days_over_365():
    # 15 Sep -> 6 Dec 2026 = 82 actual days. Textbook: 1000 * 5% * 82 / 365.
    b = make_bond(day_count=DC.ACT_365F, settlement_date=date(2026, 12, 6))
    assert close(accrued_interest(b, build_schedule(b)), D(1000) * D("0.05") * 82 / D(365), D("1e-20"))


def test_accrued_act_360_is_face_rate_days_over_360():
    b = make_bond(day_count=DC.ACT_360, settlement_date=date(2026, 12, 6))
    assert close(accrued_interest(b, build_schedule(b)), D(1000) * D("0.05") * 82 / D(360), D("1e-20"))


def test_accrued_icma_is_actual_days_share_of_actual_period():
    b = make_bond(day_count=DC.ACT_ACT_ICMA, settlement_date=date(2026, 12, 6))     # 82 of 181 days
    assert close(accrued_interest(b, build_schedule(b)), D(25) * D(82) / D(181), D("1e-20"))


def test_30e_360_differs_from_us_only_on_the_31st():
    us = make_bond(day_count=DC.THIRTY_360_US, issue_date=date(2024, 1, 31), maturity_date=date(2027, 1, 31),
                   frequency=2, settlement_date=date(2024, 3, 31))
    eu = make_bond(day_count=DC.THIRTY_E_360, issue_date=date(2024, 1, 31), maturity_date=date(2027, 1, 31),
                   frequency=2, settlement_date=date(2024, 3, 31))
    assert accrued_interest(us, build_schedule(us)) == accrued_interest(eu, build_schedule(eu))   # both 60 days
    # 30 Apr 31-day-end: US keeps D2=31 only if D1<30; here D1=30 -> both give the same; difference appears with D1<30:
    us2 = make_bond(day_count=DC.THIRTY_360_US, issue_date=date(2024, 1, 15), maturity_date=date(2027, 1, 15),
                    frequency=12, settlement_date=date(2024, 1, 31))
    eu2 = make_bond(day_count=DC.THIRTY_E_360, issue_date=date(2024, 1, 15), maturity_date=date(2027, 1, 15),
                    frequency=12, settlement_date=date(2024, 1, 31))
    assert accrued_interest(us2, build_schedule(us2)) > accrued_interest(eu2, build_schedule(eu2))


def test_forcing_period_ratio_accrual_on_act365f_matches_icma_style():
    b = make_bond(day_count=DC.ACT_365F, settlement_date=date(2026, 12, 6), accrual_method=AccrualMethod.PERIOD_RATIO)
    assert close(accrued_interest(b, build_schedule(b)), D(25) * D(82) / D(181), D("1e-20"))


def test_clean_price_is_dirty_minus_independently_computed_accrued():
    b = make_bond(day_count=DC.ACT_365F, settlement_date=date(2026, 12, 6), market_yield=D("0.07"))
    dirty, accrued = ref_dirty_and_accrued(b)
    assert abs(price_bond(b).clean_price - (dirty - accrued)) < D("1e-25")      # not a tautology: ref shares no code

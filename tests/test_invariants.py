"""The ten financial invariants from the project brief."""
from datetime import date, timedelta
from decimal import Decimal as D
import itertools

import pytest

from src.engine.day_count import year_fraction
from src.engine.pricing import accrued_interest, price_bond
from src.engine.schedule import build_schedule, coupon_dates
from src.errors import BondValidationError, UnsupportedScheduleError
from src.models.bond import DayCount
from tests.helpers import close, make_bond

CONVENTIONS = list(DayCount)
FREQS = (1, 2, 4, 12)


def bond_grid():
    for dc, f in itertools.product(CONVENTIONS, FREQS):
        for cr in (D(0), D("0.035"), D("0.12")):
            yield make_bond(day_count=dc, frequency=f, coupon_rate=cr,
                            issue_date=date(2024, 1, 31 if f == 12 else 15),
                            maturity_date=date(2031, 1, 31 if f == 12 else 15),
                            settlement_date=date(2026, 5, 20))


# 1
def test_dirty_equals_clean_plus_accrued():
    for b in bond_grid():
        r = price_bond(b)
        assert close(r.dirty_price, r.clean_price + r.accrued_interest)


# 2 & 3
def test_price_strictly_decreasing_in_yield():
    for b in bond_grid():
        prices = [price_bond(make_bond(**{**b.__dict__, "market_yield": D(y) / 1000})).dirty_price
                  for y in (0, 10, 30, 60, 100, 200)]
        assert all(a > c for a, c in zip(prices, prices[1:]))


# 4
def test_no_cash_flow_on_or_before_settlement_is_priced():
    for b in bond_grid():
        for s in (b.settlement_date, date(2027, 1, 15), b.issue_date):
            bb = make_bond(**{**b.__dict__, "settlement_date": s})
            for cf in price_bond(bb).cashflows:
                assert cf.payment_date > s and cf.year_fraction > 0


# 5
def test_principal_repaid_at_maturity_exactly_once():
    for b in bond_grid():
        flows = price_bond(b).cashflows
        assert flows[-1].payment_date == b.maturity_date and flows[-1].principal == b.face_value
        assert sum(cf.principal for cf in flows) == b.face_value


# 6
def test_deterministic():
    b = make_bond()
    first = price_bond(b)
    for _ in range(5):
        again = price_bond(b)
        assert again.dirty_price == first.dirty_price and again.cashflows == first.cashflows


# 7 (schema/business-rule level; API-level cases live in test_api.py)
def test_unsupported_schedule_rejected():
    with pytest.raises(UnsupportedScheduleError):
        coupon_dates(date(2024, 2, 1), date(2026, 1, 15), 2)


# 8
def test_zero_coupon_bonds():
    for dc, f in itertools.product(CONVENTIONS, FREQS):
        b = make_bond(coupon_rate=D(0), day_count=dc, frequency=f)
        r = price_bond(b)
        assert r.accrued_interest == 0 and r.clean_price == r.dirty_price
        assert len(r.cashflows) == 1 and r.cashflows[0].coupon == 0
        assert 0 < r.dirty_price < b.face_value


# 9
def test_no_duplicate_coupon_dates():
    for f, (i, m) in itertools.product(FREQS, [(date(2020, 2, 29), date(2028, 2, 29)),
                                               (date(2021, 8, 31), date(2030, 8, 31)),
                                               (date(2024, 1, 15), date(2044, 1, 15))]):
        try:
            ds = coupon_dates(i, m, f)
        except UnsupportedScheduleError:
            continue
        assert len(ds) == len(set(ds)) and ds == sorted(ds)


# 10: accrued interest is >= 0, never decreases within a period, and never exceeds the day-count
#     amount of the whole period (ICMA / 30/360-regular: the coupon itself)
@pytest.mark.parametrize("dc", CONVENTIONS)
@pytest.mark.parametrize("freq", FREQS)
def test_accrued_bounded_and_monotone_within_period(dc, freq):
    start = date(2023, 12, 31)
    prev_ai, prev_period = D(0), None
    for offset in range(0, 800, 3):
        b = make_bond(day_count=dc, frequency=freq, coupon_rate=D("0.06"), issue_date=date(2023, 12, 31),
                      maturity_date=date(2027, 12, 31), settlement_date=start + timedelta(days=offset))
        sch = build_schedule(b)
        ai = accrued_interest(b, sch)
        if dc is DayCount.ACT_ACT_ICMA:
            cap = D(1000) * D("0.06") / freq
        else:
            cap = D(1000) * D("0.06") * year_fraction(sch.previous_coupon, sch.next_coupon, dc)
        assert 0 <= ai <= cap + D("1e-20")
        if sch.previous_coupon == prev_period:
            assert ai >= prev_ai
        prev_ai, prev_period = ai, sch.previous_coupon


def test_dirty_price_equals_independent_reference_not_just_clean_plus_accrued():
    """Replaces the old tautological identity test (clean was *defined* as dirty - accrued)."""
    from tests.reference import ref_dirty_and_accrued
    for dc in (DayCount.ACT_365F, DayCount.THIRTY_360_US, DayCount.ACT_ACT_ICMA):
        b = make_bond(day_count=dc, settlement_date=date(2025, 5, 20))
        dirty, accrued = ref_dirty_and_accrued(b)
        r = price_bond(b)
        assert abs(r.dirty_price - dirty) < D("1e-25") and abs(r.clean_price - (dirty - accrued)) < D("1e-25")

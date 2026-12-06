"""Stress, adversarial and concurrency conditions."""
import decimal
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.analytics import compute_analytics
from src.engine.batch import price_many, price_summary
from src.engine.pricing import price_bond
from src.engine.schedule import MAX_COUPON_DATES, coupon_dates
from src.errors import UnsupportedScheduleError
from src.models.bond import DayCount as DC
from tests.helpers import make_bond


def test_schedule_work_is_bounded_regardless_of_dates():
    """Previously 1 Jan 0001 -> 31 Dec 9999 monthly produced ~120k flows (3.3 s per request)."""
    with pytest.raises(UnsupportedScheduleError):
        coupon_dates(date(1, 1, 31), date(9999, 12, 31), 12)
    assert len(coupon_dates(date(1925, 1, 15), date(2025, 1, 15), 12)) == MAX_COUPON_DATES + 1


def test_maximum_supported_bond_prices_fast_and_exactly():
    b = make_bond(issue_date=date(1925, 1, 15), maturity_date=date(2025, 1, 15), settlement_date=date(1925, 1, 15),
                  frequency=12, coupon_rate=D("0.06"), market_yield=D("0.06"), day_count=DC.THIRTY_360_US)
    t = time.perf_counter()
    r = price_bond(b)
    assert len(r.cashflows) == 1200 and abs(r.dirty_price - 1000) < D("1e-30")
    assert time.perf_counter() - t < 1.0
    assert len(compute_analytics(b).sensitivity) == 13


def test_results_independent_of_callers_decimal_context():
    """Determinism: a hostile ambient context (rounding, precision, traps) must not change results."""
    b = make_bond(day_count=DC.ACT_365F, settlement_date=date(2024, 3, 3), market_yield=D("0.0713"))
    ref = price_bond(b)
    hostile = decimal.Context(prec=5, rounding=decimal.ROUND_DOWN, traps=[])
    with decimal.localcontext(hostile):
        got = price_bond(b)
    assert (got.dirty_price, got.accrued_interest, got.clean_price) == (ref.dirty_price, ref.accrued_interest, ref.clean_price)


def test_concurrent_pricing_is_deterministic_across_threads():
    bonds = [make_bond(frequency=f, day_count=dc, market_yield=D("0.03") + D(i) / 100, settlement_date=date(2025, 6, 1 + i))
             for i, (f, dc) in enumerate((f, dc) for f in (1, 2, 4, 12) for dc in DC)]
    serial = [price_bond(b).dirty_price for b in bonds]
    with ThreadPoolExecutor(16) as pool:
        for _ in range(5):
            assert list(pool.map(lambda b: price_bond(b).dirty_price, bonds * 4)) == serial * 4


def test_batch_isolates_failures_and_preserves_order():
    good = make_bond()
    bad = make_bond(issue_date=date(2023, 3, 1))          # irregular first period
    out = price_many([good, bad, good], workers=1)
    assert [s.ok for s in out] == [True, False, True] and out[0] == out[2] and "irregular" in out[1].error


def test_process_pool_matches_serial_exactly():
    bonds = [make_bond(frequency=f, market_yield=D("0.02") + D(i) / 1000) for i in range(40) for f in (1, 2)]
    assert price_many(bonds, workers=2, with_analytics=True) == [price_summary(b, True) for b in bonds]


@pytest.mark.parametrize("y", [D("-0.5"), D("10")])
def test_extreme_but_allowed_yields_price_finitely(y):
    r = price_bond(make_bond(market_yield=y))
    assert r.dirty_price.is_finite() and r.dirty_price > 0

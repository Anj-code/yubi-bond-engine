from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.pricing import price_bond
from src.engine.yield_solver import solve_yield
from src.errors import BondValidationError
from src.models.bond import DayCount as DC
from tests.helpers import make_bond


@pytest.mark.parametrize("dc", list(DC))
@pytest.mark.parametrize("freq", [1, 2, 4, 12])
@pytest.mark.parametrize("y", [D("-0.01"), D("0.0001"), D("0.06"), D("0.35"), D("2.5")])
def test_price_to_yield_roundtrip(dc, freq, y):
    b = make_bond(day_count=dc, frequency=freq, market_yield=y, settlement_date=date(2025, 5, 20))
    p = price_bond(b)
    assert abs(solve_yield(b, p.clean_price) - y) < D("1e-18")
    assert abs(solve_yield(b, p.dirty_price, "dirty") - y) < D("1e-18")


def test_zero_coupon_roundtrip_and_known_value():
    b = make_bond(coupon_rate=D(0), day_count=DC.THIRTY_360_US, issue_date=date(2024, 1, 15),
                  settlement_date=date(2024, 1, 15), maturity_date=date(2034, 1, 15))
    assert abs(solve_yield(b, D(1000) / D("1.03") ** 20) - D("0.06")) < D("1e-18")


@pytest.mark.parametrize("price", [D("0.000001"), D("1e12")])
def test_unreachable_price_is_a_clean_validation_error(price):
    with pytest.raises(BondValidationError):
        solve_yield(make_bond(), price)


@pytest.mark.parametrize("bad", [D("0"), D("-5"), D("NaN")])
def test_invalid_price_rejected(bad):
    with pytest.raises(BondValidationError):
        solve_yield(make_bond(), bad)

from datetime import date
from decimal import Decimal as D

import pytest

from src.engine.fx import FxQuote, convert_valuation
from src.engine.pricing import price_bond
from tests.helpers import make_bond

Q = FxQuote("USD", "INR", D("83.2517"), "manual test rate", date(2026, 12, 1))


def test_conversion_preserves_dirty_equals_clean_plus_accrued_exactly():
    r = price_bond(make_bond())
    out = convert_valuation(r.clean_price, r.dirty_price, r.accrued_interest, D(1), Q)
    assert out.clean_price + out.accrued_interest == out.dirty_price


@pytest.mark.parametrize("rate", [D("0.000001"), D("0.5"), D(1), D("83.2517"), D("1234567.891")])
def test_converted_values_within_one_ulp_of_direct_conversion(rate):
    r = price_bond(make_bond())
    q = FxQuote("USD", "INR", rate, "t", date(2026, 12, 1))
    clean = r.clean_price.quantize(D("0.000001")); dirty = r.dirty_price.quantize(D("0.000001"))
    acc = dirty - clean
    out = convert_valuation(clean, dirty, acc, None, q)
    assert abs(out.clean_price - clean * rate) <= D("0.000002")
    assert out.dv01 is None


def test_rate_of_one_is_identity_and_inverse_roundtrip_is_close():
    out = convert_valuation(D("944.5"), D("956.25"), D("11.75"), D("0.5"), FxQuote("USD", "EUR", D(1), "t", date(2026, 1, 1)))
    assert (out.clean_price, out.dirty_price, out.accrued_interest, out.dv01) == (D("944.5"), D("956.25"), D("11.75"), D("0.5"))
    fwd = convert_valuation(D("944.5"), D("956.25"), D("11.75"), None, Q)
    back = convert_valuation(fwd.clean_price, fwd.dirty_price, fwd.accrued_interest, None,
                             FxQuote("INR", "USD", 1 / Q.rate, "t", date(2026, 1, 1)))
    assert abs(back.dirty_price - D("956.25")) < D("0.00001")


def test_denomination_does_not_change_price():
    # The engine has no currency input at all: the same terms always give the same numbers.
    a = price_bond(make_bond(currency="USD")); b = price_bond(make_bond(currency="INR"))
    assert a.dirty_price == b.dirty_price and a.clean_price == b.clean_price

from datetime import date
from decimal import Decimal as D

from src.engine.analytics import compute_analytics
from src.engine.cashflows import generate_cashflows
from src.engine.pricing import accrued_interest, discount_factor, price_bond
from src.engine.schedule import build_schedule
from src.models.bond import DayCount
from tests.helpers import close, make_bond

TOL = D("1e-20")


def par_bond(**kw):
    base = dict(day_count=DayCount.THIRTY_360_US, issue_date=date(2024, 1, 15),
                settlement_date=date(2024, 1, 15), maturity_date=date(2029, 1, 15),
                market_yield=D("0.05"))
    return make_bond(**{**base, **kw})


def test_par_bond_prices_at_par():
    r = price_bond(par_bond())
    assert abs(r.dirty_price - 1000) < TOL and r.accrued_interest == 0


def test_zero_coupon_matches_closed_form():
    b = par_bond(coupon_rate=D(0), market_yield=D("0.06"))
    r = price_bond(b)
    assert len(r.cashflows) == 1 and r.cashflows[0].principal == 1000
    assert abs(r.dirty_price - D(1000) / D("1.03") ** 10) < TOL


def test_discount_factor_formula():
    assert abs(discount_factor(D("0.06"), 2, D("1.5")) - 1 / D("1.03") ** 3) < TOL


def test_coupon_amount_and_final_cashflow():
    b = make_bond()
    flows = generate_cashflows(b, build_schedule(b))
    assert all(cf.coupon == D(25) for cf in flows)
    assert flows[-1].principal == 1000 and flows[-1].total == 1025
    assert all(cf.principal == 0 for cf in flows[:-1])


def test_accrued_interest_mid_period_30_360():
    b = make_bond(day_count=DayCount.THIRTY_360_US, settlement_date=date(2026, 12, 15))
    # 3 months of a 6-month period -> half the 25 coupon
    assert accrued_interest(b, build_schedule(b)) == D("12.5")


def test_clean_plus_accrued_is_dirty():
    r = price_bond(make_bond())
    assert close(r.clean_price + r.accrued_interest, r.dirty_price)


def test_pv_sum_equals_dirty():
    r = price_bond(make_bond())
    assert close(sum(cf.present_value for cf in r.cashflows), r.dirty_price)


def test_modified_duration_matches_numerical_derivative():
    b = make_bond()
    a = compute_analytics(b, [])
    h = D("0.00001")
    up = price_bond(make_bond(market_yield=b.market_yield + h)).dirty_price
    dn = price_bond(make_bond(market_yield=b.market_yield - h)).dirty_price
    d_num = -(up - dn) / (2 * h) / a.dirty_price
    c_num = (up + dn - 2 * a.dirty_price) / (h * h) / a.dirty_price
    assert abs(d_num - a.modified_duration) < D("1e-6")
    assert abs(c_num - a.convexity) < D("1e-3")


def test_macaulay_of_zero_coupon_is_time_to_maturity():
    b = par_bond(coupon_rate=D(0))
    assert abs(compute_analytics(b, []).macaulay_duration - 5) < TOL


def test_second_order_approximation_is_close_for_small_shocks():
    a = compute_analytics(make_bond(), [-50, 0, 50])
    for p in a.sensitivity:
        assert abs(p.approx_dirty_price - p.dirty_price) / p.dirty_price < D("0.0005")

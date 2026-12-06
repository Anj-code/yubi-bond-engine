"""One or more tests per audit finding. Expected values are computed independently
(Fraction arithmetic or by hand), never by calling the code under test."""
from datetime import date, timedelta
from decimal import Decimal as D
from fractions import Fraction

import pytest

from src.engine.analytics import compute_analytics
from src.engine.elasticity import demand_at_price
from src.engine.pricing import accrued_interest, discount_factor, discount_factors, price_bond
from src.engine.schedule import build_schedule, coupon_dates
from src.errors import BondValidationError, UnsupportedScheduleError
from src.models.bond import DayCount as DC
from tests.helpers import close, make_bond


def F(x) -> D:
    """Exact Fraction -> Decimal at 50 digits for comparison."""
    return D(x.numerator) / D(x.denominator)


# ---- D. schedule: end-of-month rule (finding S1) --------------------------------------
@pytest.mark.parametrize("issue,mat,freq,expected", [
    (date(2024, 1, 31), date(2024, 4, 30), 12, [date(2024, 1, 31), date(2024, 2, 29), date(2024, 3, 31), date(2024, 4, 30)]),
    (date(2023, 10, 31), date(2024, 4, 30), 2, [date(2023, 10, 31), date(2024, 4, 30)]),
    (date(2024, 3, 31), date(2024, 6, 30), 4, [date(2024, 3, 31), date(2024, 6, 30)]),
    (date(2024, 5, 31), date(2024, 11, 30), 2, [date(2024, 5, 31), date(2024, 11, 30)]),
    (date(2024, 9, 30), date(2025, 9, 30), 1, [date(2024, 9, 30), date(2025, 9, 30)]),
    (date(2027, 2, 28), date(2028, 2, 29), 1, [date(2027, 2, 28), date(2028, 2, 29)]),   # leap Feb
    (date(2024, 2, 29), date(2025, 2, 28), 1, [date(2024, 2, 29), date(2025, 2, 28)]),
])
def test_month_end_schedules_are_regular(issue, mat, freq, expected):
    assert coupon_dates(issue, mat, freq) == expected


def test_day_30_anchor_kept_when_issue_is_not_month_end():
    # Issue on the 30th, maturity 30 Apr: anchor-day rule, so the middle date is 30 Oct, not 31 Oct.
    assert coupon_dates(date(2023, 10, 30), date(2024, 4, 30), 2) == [date(2023, 10, 30), date(2024, 4, 30)]
    # Both ends month-end: automatic rule means month-end (31 Oct); the explicit override keeps the 30th.
    auto = coupon_dates(date(2023, 4, 30), date(2024, 4, 30), 2)
    assert auto == [date(2023, 4, 30), date(2023, 10, 31), date(2024, 4, 30)]
    forced = coupon_dates(date(2023, 4, 30), date(2024, 4, 30), 2, end_of_month=False)
    assert forced == [date(2023, 4, 30), date(2023, 10, 30), date(2024, 4, 30)]
    assert coupon_dates(date(2024, 1, 31), date(2024, 4, 30), 12, end_of_month=True)[1] == date(2024, 2, 29)


@pytest.mark.parametrize("issue,mat,freq", [
    (date(2024, 1, 15), date(2024, 4, 30), 12),   # irregular first period
    (date(2024, 1, 30), date(2024, 7, 31), 12),   # day 30 vs month-end mismatch -> reject
    (date(2024, 2, 1), date(2026, 1, 15), 2),
])
def test_irregular_still_rejected(issue, mat, freq):
    with pytest.raises(UnsupportedScheduleError):
        coupon_dates(issue, mat, freq)


# ---- engine guards (finding S2) --------------------------------------------------------
@pytest.mark.parametrize("settle", [date(2033, 3, 15), date(2040, 1, 1), date(2023, 3, 14), date(2000, 1, 1)])
def test_build_schedule_rejects_settlement_outside_life(settle):
    with pytest.raises(BondValidationError):
        build_schedule(make_bond(settlement_date=settle))


def test_settlement_on_every_coupon_date_and_between():
    b0 = make_bond()
    dates = coupon_dates(b0.issue_date, b0.maturity_date, 2)
    for i, d in enumerate(dates[:-1]):
        s = build_schedule(make_bond(settlement_date=d))
        assert s.previous_coupon == d and s.next_coupon == dates[i + 1]
        assert d not in s.payment_dates and len(s.payment_dates) == len(dates) - 1 - i
        assert accrued_interest(make_bond(settlement_date=d), s) == 0
        mid = d + timedelta(days=1)
        assert build_schedule(make_bond(settlement_date=mid)).previous_coupon == d


# ---- C. accrued interest: independent reference values --------------------------------
def _bond(dc, settle):
    return make_bond(day_count=dc, settlement_date=settle)   # coupon 25.00 semiannual, 15 Mar / 15 Sep


def _ai(b):
    return accrued_interest(b, build_schedule(b))


def test_accrued_30_360_matches_textbook_days_over_180():
    # 15 Sep -> 6 Dec under 30/360: 3*30 + (6-15) = 81 days. Textbook AI = 25 * 81/180 = 11.25
    assert close(_ai(_bond(DC.THIRTY_360_US, date(2026, 12, 6))), D("11.25"))


def test_accrued_act_act_isda_across_leap_year():
    # Period 15 Dec 2023 -> 15 Jun 2024, settle 1 Mar 2024. ISDA: face*rate*dcf, each span split by year length.
    b = make_bond(day_count=DC.ACT_ACT_ISDA, issue_date=date(2023, 6, 15), maturity_date=date(2028, 6, 15),
                  settlement_date=date(2024, 3, 1))
    num = Fraction(17, 365) + Fraction(60, 366)       # 15 Dec->1 Jan 2024 | 1 Jan->1 Mar 2024
    assert close(_ai(b), F(50 * num), D("1e-20"))


def test_accrued_act_365f_stays_below_full_period_amount_the_day_before_coupon():
    # 14 Mar 2027 is 180 of the 181 days: face*rate*180/365 = 24.657..., just under the 181-day amount 24.795...
    b = make_bond(day_count=DC.ACT_365F, settlement_date=date(2027, 3, 14))
    assert D(24) < _ai(b) < D(1000) * D("0.05") * 181 / D(365)


# ---- A/E. pricing vs analytics consistency ---------------------------------------------
def test_fast_period_discount_factors_match_exact_power_on_1200_flows():
    from decimal import localcontext
    from src.engine.pricing import period_discount_factors
    ps = [D(i) + D("0.37") for i in range(1200)]
    for y, m in [(D("0.06"), 12), (D("-0.01"), 12), (D("0.5"), 4)]:
        fast = period_discount_factors(y, m, ps)
        with localcontext() as c:
            c.prec = 100
            base = 1 + y / m
            assert max(abs(a - 1 / base ** p) for a, p in zip(fast, ps)) < D("1e-30")


def test_batch_discount_factors_match_direct_power():
    from decimal import localcontext
    from src.engine.context import BASE_CONTEXT
    with localcontext(BASE_CONTEXT):
        ts = [D(i) / D(12) for i in range(1, 361)]
    for y, m in [(D("0.06"), 2), (D("0.0001"), 12), (D("0.35"), 1), (D("-0.01"), 4), (D(0), 2)]:
        for t, df in zip(ts, discount_factors(y, m, ts)):
            assert abs(df - discount_factor(y, m, t)) < D("1e-30")


@pytest.mark.parametrize("dc", list(DC))
@pytest.mark.parametrize("freq", [1, 2, 4, 12])
def test_analytics_agree_with_numerical_derivatives_of_pricer(dc, freq):
    b = make_bond(day_count=dc, frequency=freq, issue_date=date(2023, 3, 15 if freq != 12 else 15))
    a = compute_analytics(b, [])
    h = D("0.000001")
    up = price_bond(make_bond(**{**b.__dict__, "market_yield": b.market_yield + h})).dirty_price
    dn = price_bond(make_bond(**{**b.__dict__, "market_yield": b.market_yield - h})).dirty_price
    d_num = -(up - dn) / (2 * h) / a.dirty_price
    c_num = (up + dn - 2 * a.dirty_price) / (h * h) / a.dirty_price
    assert abs(d_num - a.modified_duration) < D("1e-6")
    assert abs(c_num - a.convexity) < D("1e-3")
    dv01_num = (dn - up) / (2 * h) / 10000          # price change per +1bp, positive
    assert abs(a.dv01 - dv01_num) < D("1e-6") and a.dv01 > 0


def test_dv01_units_scale_with_face_value():
    a1 = compute_analytics(make_bond(face_value=D(1000)), [])
    a2 = compute_analytics(make_bond(face_value=D(2000)), [])
    assert close(a2.dv01, 2 * a1.dv01, D("1e-15")) and close(a2.modified_duration, a1.modified_duration)


@pytest.mark.parametrize("y", [D("0.0001"), D("0.02"), D("0.5"), D("2")])
def test_zero_coupon_duration_is_maturity_at_extreme_yields(y):
    b = make_bond(coupon_rate=D(0), day_count=DC.THIRTY_360_US, issue_date=date(2024, 1, 15),
                  settlement_date=date(2024, 1, 15), maturity_date=date(2034, 1, 15), market_yield=y)
    a = compute_analytics(b, [])
    assert close(a.macaulay_duration, D(10), D("1e-20"))
    assert close(a.modified_duration, 10 / (1 + y / 2), D("1e-20"))


# ---- F. sensitivity transparency --------------------------------------------------------
def test_invalid_shocks_are_reported_not_hidden():
    b = make_bond(frequency=1, market_yield=D("0.01"))
    a = compute_analytics(b, [-20000, -100, 0, 100])
    assert a.skipped_shocks_bps == [-20000]
    assert [p.shock_bps for p in a.sensitivity] == [-100, 0, 100]
    prices = [p.dirty_price for p in a.sensitivity]
    assert prices == sorted(prices, reverse=True)


def test_default_shocks_all_present_for_normal_yield():
    a = compute_analytics(make_bond(), None)
    assert len(a.sensitivity) == 13 and a.skipped_shocks_bps == []


# ---- G. elasticity numerics --------------------------------------------------------------
@pytest.mark.parametrize("bad", [D("NaN"), D("Infinity"), D("-Infinity")])
def test_elasticity_rejects_non_finite(bad):
    for args in [(bad, D(1), D(1), D(1)), (D(1), bad, D(1), D(1)), (D(1), D(1), bad, D(1)), (D(1), D(1), D(1), bad)]:
        with pytest.raises(ValueError):
            demand_at_price(*args)


@pytest.mark.parametrize("args", [(D(1), D(0), D(1), D(1)), (D(1), D(-1), D(1), D(1)), (D(1), D(1), D(-1), D(1)),
                                  (D(-1), D(1), D(1), D(1)), (D(1), D(1), D(1), D(0))])
def test_elasticity_rejects_nonpositive_or_negative(args):
    with pytest.raises(ValueError):
        demand_at_price(*args)


def test_elasticity_extreme_but_supported_range_is_finite():
    # API bounds: P in [1e-9, 1e12], eps <= 100 -> ratio^100 up to 1e2100: representable, no overflow.
    q = demand_at_price(D(1), D("1e-9"), D(100), D("1e12"))
    assert q.is_finite() and q > 0
    q = demand_at_price(D(1), D("1e12"), D(100), D("1e-9"))
    assert q.is_finite() and q > 0


def test_elasticity_unrepresentable_result_is_an_error_not_silent_zero():
    with pytest.raises(ValueError):
        demand_at_price(D(1), D("1e-400000"), D(100), D("1e400000"))


def test_elasticity_matches_hand_value():
    # eps=2, price +10% -> Q = 1000 * 1.1^-2 = 826.446280991735...
    assert abs(demand_at_price(D(1000), D(100), D(2), D(110)) - F(Fraction(1000 * 10000, 12100))) < D("1e-25")

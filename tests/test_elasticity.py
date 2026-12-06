from decimal import Decimal as D

import pytest

from src.engine.elasticity import classify, demand_at_price, demand_curve, estimate_elasticity


def test_unit_elasticity_halving_price_doubles_demand():
    assert abs(demand_at_price(D(100), D(50), D(1), D(25)) - 200) < D("1e-30")


def test_zero_elasticity_demand_constant():
    assert demand_at_price(D(100), D(50), D(0), D(80)) == 100


def test_reference_price_returns_reference_demand():
    assert abs(demand_at_price(D(123), D(97), D("1.7"), D(97)) - 123) < D("1e-30")


def test_demand_falls_as_price_rises():
    qs = [p.demand for p in demand_curve(D(1000), D(100), D("1.5"))]
    assert qs == sorted(qs, reverse=True)


def test_revenue_direction_matches_classification():
    inel = demand_curve(D(1000), D(100), D("0.5"))
    assert inel[-1].revenue > inel[0].revenue and classify(D("0.5")).startswith("inelastic")
    el = demand_curve(D(1000), D(100), D(2))
    assert el[-1].revenue < el[0].revenue and classify(D(2)).startswith("elastic")


@pytest.mark.parametrize("p", [D(0), D(-1)])
def test_nonpositive_price_rejected(p):
    with pytest.raises(ValueError):
        demand_at_price(D(1), D(1), D(1), p)


# ---- estimating epsilon from data -------------------------------------------------------
def test_estimator_recovers_exact_power_law():
    prices = [D(p) for p in (50, 80, 100, 130, 200)]
    qty = [D(1000) * (p / D(100)) ** D("-1.7") for p in prices]
    est = estimate_elasticity(prices, qty)
    assert abs(est.elasticity - D("1.7")) < D("1e-25") and abs(est.r_squared - 1) < D("1e-25") and est.n == 5
    assert abs(est.std_error) < D("1e-20")


def test_estimator_noisy_data_has_r2_below_one_and_positive_se():
    est = estimate_elasticity([D(p) for p in (90, 95, 100, 105, 110)], [D(q) for q in (1210, 1105, 1020, 940, 900)])
    assert D("0.5") < est.r_squared < 1 and est.std_error > 0 and est.elasticity > 0


@pytest.mark.parametrize("prices,qty", [([D(1), D(2)], [D(1), D(2)]), ([D(1)] * 3, [D(1), D(2), D(3)]),
                                        ([D(1), D(2), D(0)], [D(1)] * 3), ([D(1), D(2), D(3)], [D(1), D("NaN"), D(2)])])
def test_estimator_rejects_degenerate_input(prices, qty):
    with pytest.raises(ValueError):
        estimate_elasticity(prices, qty)

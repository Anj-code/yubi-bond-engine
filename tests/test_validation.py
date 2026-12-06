from datetime import date

import pytest

pydantic = pytest.importorskip("pydantic")

from src.errors import BondValidationError  # noqa: E402
from src.models.schemas import BondRequest  # noqa: E402
from src.services.validator import validate_bond  # noqa: E402

GOOD = dict(face_value="1000", coupon_rate="0.05", issue_date="2023-03-15",
            settlement_date="2026-12-06", maturity_date="2033-03-15",
            coupon_frequency=2, market_yield="0.06", day_count="ACT/ACT ISDA", currency="USD")


def req(**over):
    return BondRequest(**{**GOOD, **over})


def test_valid_request_passes():
    assert validate_bond(req()).frequency == 2


@pytest.mark.parametrize("bad", ["2024-02-30", "2024-13-01", "not-a-date", "2023-02-29"])
def test_invalid_calendar_dates_rejected_by_schema(bad):
    with pytest.raises(pydantic.ValidationError):
        req(issue_date=bad)


@pytest.mark.parametrize("freq", [0, 3, 5, 6, 24, -1])
def test_unsupported_frequency_rejected(freq):
    with pytest.raises(BondValidationError) as e:
        validate_bond(req(coupon_frequency=freq))
    assert e.value.details[0]["field"] == "coupon_frequency"


@pytest.mark.parametrize("over,field", [
    (dict(face_value="0"), "face_value"),
    (dict(face_value="-5"), "face_value"),
    (dict(coupon_rate="-0.01"), "coupon_rate"),
    (dict(coupon_rate="5"), "coupon_rate"),
    (dict(maturity_date="2023-03-15"), "maturity_date"),
    (dict(settlement_date="2022-01-01"), "settlement_date"),
    (dict(settlement_date="2033-03-15"), "settlement_date"),
    (dict(currency="XXX"), "currency"),
    (dict(market_yield="-3"), "market_yield"),
    (dict(market_yield="-0.51"), "market_yield"),
    (dict(issue_date="1900-01-01", settlement_date="1950-01-01", maturity_date="2050-01-01"), "maturity_date"),   # >100y
    (dict(day_count="ACT/ACT ICMA", accrual_method="DAY_COUNT"), "accrual_method"),
])
def test_business_rules(over, field):
    with pytest.raises(BondValidationError) as e:
        validate_bond(req(**over))
    assert field in [d["field"] for d in e.value.details]


def test_unknown_day_count_rejected():
    with pytest.raises(pydantic.ValidationError):
        req(day_count="ACT/999")


# ---- audit additions (need Pydantic; run after `pip install -r requirements.txt`) ----------
from src.models.schemas import ElasticityRequest, FxConvertRequest  # noqa: E402
from src.services.validator import validate_fx  # noqa: E402

FX = dict(source_currency="USD", target_currency="INR", rate="83.25", rate_source="manual", rate_date="2026-12-01",
          clean_price="944.5", dirty_price="956.25", accrued_interest="11.75", dv01="0.5")


def fx(**o):
    return FxConvertRequest(**{**FX, **o})


def test_fx_valid():
    assert validate_fx(fx()).rate == pytest.importorskip("decimal").Decimal("83.25")


@pytest.mark.parametrize("over", [dict(rate="0"), dict(rate="-1"), dict(rate="1e12"), dict(target_currency="XXX"),
                                  dict(target_currency="USD", rate="2"), dict(rate="NaN"), dict(rate="Infinity")])
def test_fx_rejections(over):
    with pytest.raises((BondValidationError, pydantic.ValidationError)):
        validate_fx(fx(**over))


def test_fx_requires_source_and_date():
    for missing in ("rate_source", "rate_date"):
        with pytest.raises(pydantic.ValidationError):
            FxConvertRequest(**{k: v for k, v in FX.items() if k != missing})


@pytest.mark.parametrize("over", [dict(reference_price="0"), dict(reference_price="-5"), dict(elasticity="-1"),
                                  dict(elasticity="101"), dict(reference_demand="0"), dict(reference_price="1e13"),
                                  dict(reference_price="NaN"), dict(elasticity="Infinity"),
                                  dict(price_changes_pct=["-100"]), dict(price_changes_pct=["1e9"])])
def test_elasticity_schema_rejections(over):
    base = dict(reference_price="100", reference_demand="1000", elasticity="1.5")
    with pytest.raises(pydantic.ValidationError):
        ElasticityRequest(**{**base, **over})


@pytest.mark.parametrize("over", [dict(face_value="1e16"), dict(face_value="NaN"), dict(market_yield="Infinity"),
                                  dict(coupon_rate="NaN")])
def test_extreme_bond_values_rejected(over):
    with pytest.raises((BondValidationError, pydantic.ValidationError)):
        validate_bond(req(**over))


def test_end_of_month_flag_flows_into_bond():
    assert validate_bond(req()).end_of_month is None
    assert validate_bond(req(end_of_month=False)).end_of_month is False


def test_missing_yield_is_rejected_unless_overridden():
    r = BondRequest(**{k: v for k, v in GOOD.items() if k != "market_yield"})
    with pytest.raises(BondValidationError):
        validate_bond(r)
    from decimal import Decimal
    assert validate_bond(r, market_yield=Decimal("0.05")).market_yield == Decimal("0.05")


def test_hundred_year_tenor_is_accepted():
    assert validate_bond(req(issue_date="1926-03-15", settlement_date="1926-03-15", maturity_date="2026-03-15")).frequency == 2

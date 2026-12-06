"""Business-rule validation. Turns a BondRequest into a trusted `Bond` or raises."""
from __future__ import annotations

from decimal import Decimal

from src.engine.fx import FxQuote
from src.errors import BondValidationError
from src.models.bond import AccrualMethod, Bond, DayCount
from src.models.schemas import BondRequest, FxConvertRequest

SUPPORTED_FREQUENCIES = (1, 2, 4, 12)
SUPPORTED_CURRENCIES = ("USD", "EUR", "GBP", "INR", "JPY", "CHF", "AUD", "CAD", "SGD")
MAX_YIELD = Decimal(10)      # 1000% nominal
MIN_YIELD = Decimal("-0.5")  # -50% nominal: deeper than any observed negative-rate regime
MAX_TENOR_DAYS = 100 * 366   # 100 years; with frequency <= 12 this bounds a schedule at 1,200 flows
MAX_FACE = Decimal("1e15")
FX_RATE_MIN, FX_RATE_MAX = Decimal("1e-9"), Decimal("1e9")


_UNSET = object()


def validate_bond(req: BondRequest, market_yield=_UNSET) -> Bond:
    """`market_yield` overrides req.market_yield (used for stored market data and for the yield
    solver, which passes a placeholder the solver ignores)."""
    errs: list[dict] = []

    def err(field: str, msg: str) -> None:
        errs.append({"field": field, "message": msg})

    y = req.market_yield if market_yield is _UNSET else market_yield
    if y is None:
        err("market_yield", "required (or supply instrument_id to use stored market data)")
        raise BondValidationError("Invalid bond terms", errs)
    for name, val in (("face_value", req.face_value), ("coupon_rate", req.coupon_rate), ("market_yield", y)):
        if not val.is_finite():
            err(name, "must be a finite number")
    if errs:
        raise BondValidationError("Invalid bond terms", errs)

    if req.face_value <= 0 or req.face_value > MAX_FACE:
        err("face_value", "must be greater than 0 and at most 1e15")
    if not Decimal(0) <= req.coupon_rate <= Decimal(1):
        err("coupon_rate", "must be between 0 and 1 (a fraction, e.g. 0.05 for 5%)")
    if req.coupon_frequency not in SUPPORTED_FREQUENCIES:
        err("coupon_frequency",
            f"unsupported frequency {req.coupon_frequency}; supported: "
            f"{', '.join(map(str, SUPPORTED_FREQUENCIES))} (annual, semiannual, quarterly, monthly)")
    if y > MAX_YIELD:
        err("market_yield", "must not exceed 10 (1000%)")
    elif y < MIN_YIELD:
        err("market_yield", "must be at least -0.5 (-50%)")
    ccy = req.currency.strip().upper()
    if ccy not in SUPPORTED_CURRENCIES:
        err("currency", f"unsupported currency '{req.currency}'; supported: {', '.join(SUPPORTED_CURRENCIES)}")

    if req.maturity_date <= req.issue_date:
        err("maturity_date", "must be after the issue date")
    if req.settlement_date < req.issue_date:
        err("settlement_date", "must not be before the issue date")
    if (req.maturity_date - req.issue_date).days > MAX_TENOR_DAYS:
        err("maturity_date", "tenor must not exceed 100 years")
    if req.accrual_method is AccrualMethod.DAY_COUNT and req.day_count is DayCount.ACT_ACT_ICMA:
        err("accrual_method", "ACT/ACT ICMA accrues by period ratio; use PERIOD_RATIO or leave unset")
    if req.settlement_date >= req.maturity_date:
        err("settlement_date", "must be before the maturity date (no future cash flows remain)")

    if errs:
        raise BondValidationError("Invalid bond terms", errs)

    return Bond(
        face_value=req.face_value,
        coupon_rate=req.coupon_rate,
        issue_date=req.issue_date,
        settlement_date=req.settlement_date,
        maturity_date=req.maturity_date,
        frequency=req.coupon_frequency,
        market_yield=y,
        day_count=req.day_count,
        currency=ccy,
        end_of_month=req.end_of_month,
        accrual_method=req.accrual_method,
    )


def validate_fx(req: FxConvertRequest) -> FxQuote:
    errs: list[dict] = []
    src, dst = req.source_currency.strip().upper(), req.target_currency.strip().upper()
    for name, ccy in (("source_currency", src), ("target_currency", dst)):
        if ccy not in SUPPORTED_CURRENCIES:
            errs.append({"field": name, "message": f"unsupported currency '{ccy}'; supported: {', '.join(SUPPORTED_CURRENCIES)}"})
    if not req.rate.is_finite() or not FX_RATE_MIN <= req.rate <= FX_RATE_MAX:
        errs.append({"field": "rate", "message": "must be a finite number between 1e-9 and 1e9 (target units per 1 source unit)"})
    elif src == dst and req.rate != 1:
        errs.append({"field": "rate", "message": "source and target currency are identical, so the rate must be exactly 1"})
    for name in ("clean_price", "dirty_price", "accrued_interest", "dv01"):
        v = getattr(req, name)
        if v is not None and (not v.is_finite() or abs(v) > MAX_FACE * 10):
            errs.append({"field": name, "message": "must be a finite number of reasonable size"})
    if errs:
        raise BondValidationError("Invalid FX conversion request", errs)
    return FxQuote(src, dst, req.rate, req.rate_source.strip(), req.rate_date)

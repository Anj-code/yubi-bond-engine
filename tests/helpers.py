from datetime import date
from decimal import Decimal as D

from src.models.bond import Bond, DayCount


def make_bond(**kw) -> Bond:
    base = dict(
        face_value=D("1000"), coupon_rate=D("0.05"),
        issue_date=date(2023, 3, 15), settlement_date=date(2026, 12, 6),
        maturity_date=date(2033, 3, 15), frequency=2, market_yield=D("0.06"),
        day_count=DayCount.ACT_ACT_ISDA, currency="USD",
    )
    base.update(kw)
    return Bond(**base)


TOL = D("1e-20")


def close(a, b, tol=TOL) -> bool:
    return abs(D(a) - D(b)) <= tol

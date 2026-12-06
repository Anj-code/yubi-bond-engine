"""API request schemas (Pydantic). Business rules live in services/validator.py."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from typing import Literal

from src.models.bond import AccrualMethod, DayCount


class BondRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    face_value: Decimal = Field(description="Principal repaid at maturity")
    coupon_rate: Decimal = Field(description="Annual coupon rate as a fraction, e.g. 0.05")
    issue_date: date
    settlement_date: date
    maturity_date: date
    coupon_frequency: int = Field(description="Payments per year: 1, 2, 4 or 12")
    market_yield: Decimal | None = Field(
        default=None, description="Annual nominal yield, compounded at coupon frequency. "
                                  "Omit when instrument_id is given (yield then comes from stored market data).")
    instrument_id: str | None = Field(default=None, min_length=1, max_length=64,
                                      description="Use the stored market observation for this instrument")
    accrual_method: AccrualMethod | None = Field(
        default=None, description="null = convention default (PERIOD_RATIO for ACT/ACT ICMA, else DAY_COUNT)")
    day_count: DayCount
    currency: str = "USD"
    end_of_month: bool | None = Field(
        default=None,
        description="Coupon-date rule override. null = automatic (EOM when issue and maturity are both "
                    "month-ends); true = force month-end dates; false = keep the maturity day-of-month.")


class AnalyticsRequest(BondRequest):
    yield_shocks_bps: list[int] | None = Field(default=None, max_length=101)

    @field_validator("yield_shocks_bps")
    @classmethod
    def _bounded(cls, v):
        if v is not None and any(abs(s) > 2000 for s in v):
            raise ValueError("each yield shock must be within +/-2000 bps")
        return v


class ElasticityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_price: Decimal = Field(ge=Decimal("1e-9"), le=Decimal("1e12"), description="P0")
    reference_demand: Decimal = Field(gt=0, le=Decimal("1e15"), description="Q0")
    elasticity: Decimal = Field(ge=0, le=100, description="Absolute price elasticity (epsilon)")
    current_price: Decimal | None = Field(default=None, ge=Decimal("1e-9"), le=Decimal("1e12"),
                                          description="P; optional extra scenario")
    price_changes_pct: list[Decimal] | None = Field(default=None, max_length=201)

    @field_validator("price_changes_pct")
    @classmethod
    def _above_minus_100(cls, v):
        if v is not None and any((not x.is_finite()) or not Decimal(-100) < x <= Decimal(100000) for x in v):
            raise ValueError("each price change must be a finite percentage in (-100, 100000]")
        return v


class FxConvertRequest(BaseModel):
    """Re-express an already-priced result in a reporting currency (explicit rate only)."""
    model_config = ConfigDict(extra="forbid")

    source_currency: str = Field(description="Bond denomination currency")
    target_currency: str = Field(description="Reporting currency")
    rate: Decimal = Field(description="Target units per 1 source unit")
    rate_source: str = Field(min_length=1, max_length=100, description="Where the rate came from")
    rate_date: date = Field(description="Date the rate applies to")
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal
    dv01: Decimal | None = None


class BatchPriceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bonds: list[BondRequest] = Field(min_length=1, max_length=1000)


class YieldRequest(BondRequest):
    """Solve the yield that reproduces a quoted price. `market_yield` is not used."""
    price: Decimal = Field(gt=0, le=Decimal("1e15"))
    price_type: Literal["clean", "dirty"] = "clean"


class MarketObservationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    instrument_id: str = Field(min_length=1, max_length=64)
    market_yield: Decimal
    source: str = Field(min_length=1, max_length=100)
    currency: str = "USD"
    observed_at: datetime | None = Field(default=None, description="Timezone-aware; default = now (UTC)")


class PriceObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: Decimal = Field(gt=0, le=Decimal("1e12"))
    quantity: Decimal = Field(gt=0, le=Decimal("1e15"))


class ElasticityEstimateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observations: list[PriceObservation] = Field(min_length=3, max_length=500)

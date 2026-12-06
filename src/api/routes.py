from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter

from src.engine import elasticity as demand
from src.engine.analytics import compute_analytics
from src.engine.context import to_places
from src.engine.fx import convert_valuation
from src.engine.pricing import price_bond
from src.engine.yield_solver import solve_yield
from src.errors import BondValidationError, EngineError
from src.models.bond import Bond
from src.models.schemas import (AnalyticsRequest, BatchPriceRequest, BondRequest, ElasticityEstimateRequest,
                                ElasticityRequest, FxConvertRequest, MarketObservationRequest, YieldRequest)
from src.services.market_data import (STORE, DataStatus, MarketDataError, MarketObservation, assess,
                                      resolve_market_yield)
from src.services.validator import validate_bond, validate_fx

router = APIRouter()

# Money/yield figures are returned as strings so no precision is lost in JSON.
_P = 6   # price places
_R = 10  # ratio places


def _s(x: Decimal, places: int = _P) -> str:
    return to_places(x, places)


@router.get("/health")
def health():
    return {"status": "ok"}


def _bond_for(req: BondRequest) -> tuple[Bond, dict | None]:
    """Validated Bond plus market-data provenance when the yield came from a stored observation."""
    if req.instrument_id is None:
        return validate_bond(req), None
    if req.market_yield is not None:
        raise BondValidationError("Invalid bond terms", [{
            "field": "instrument_id", "message": "give either market_yield or instrument_id, not both"}])
    y, obs, status = resolve_market_yield(req.instrument_id)
    return validate_bond(req, market_yield=y), {
        "instrument_id": obs.instrument_id, "market_yield": str(y), "source": obs.source,
        "observed_at": obs.observed_at.isoformat(), "status": status.value}


def _price_payload(bond: Bond) -> dict:
    r = price_bond(bond)
    # Round dirty and accrued once for display, then derive clean from the rounded
    # figures so the response satisfies dirty == clean + accrued exactly.
    dirty_s, accrued_s = _s(r.dirty_price), _s(r.accrued_interest)
    return {
        "currency": bond.currency,
        "clean_price": _s(Decimal(dirty_s) - Decimal(accrued_s)),
        "dirty_price": dirty_s,
        "accrued_interest": accrued_s,
        "previous_coupon_date": r.schedule.previous_coupon.isoformat(),
        "next_coupon_date": r.schedule.next_coupon.isoformat(),
        "cashflows": [
            {
                "payment_date": cf.payment_date.isoformat(),
                "coupon": _s(cf.coupon),
                "principal": _s(cf.principal),
                "total": _s(cf.total),
                "periods": _s(cf.periods, 8),
                "year_fraction": _s(cf.year_fraction, 8),
                "discount_factor": _s(cf.discount_factor, _R),
                "present_value": _s(cf.present_value),
            }
            for cf in r.cashflows
        ],
    }


@router.post("/price")
def price(req: BondRequest):
    bond, md = _bond_for(req)
    out = _price_payload(bond)
    if md:
        out["market_data"] = md
    return out


@router.post("/price/batch")
def price_batch(req: BatchPriceRequest):
    """Up to 1,000 bonds; one bad bond yields an error entry, never a failed batch."""
    results = []
    for i, item in enumerate(req.bonds):
        try:
            bond, md = _bond_for(item)
            payload = _price_payload(bond)
            payload.pop("cashflows")          # batch returns headline figures only
            if md:
                payload["market_data"] = md
            results.append({"index": i, "ok": True, "result": payload})
        except EngineError as exc:
            results.append({"index": i, "ok": False, "error": {"code": exc.code, "message": exc.message,
                                                               "details": exc.details}})
        except ArithmeticError:
            results.append({"index": i, "ok": False, "error": {
                "code": "NUMERIC_RANGE", "message": "A calculation left the supported numeric range", "details": []}})
    return {"count": len(results), "failed": sum(1 for r in results if not r["ok"]), "results": results}


@router.post("/yield")
def solve_yield_endpoint(req: YieldRequest):
    """Yield-to-maturity that reproduces a quoted clean or dirty price."""
    bond = validate_bond(req, market_yield=Decimal("0.05"))      # placeholder; the solver ignores it
    y = solve_yield(bond, req.price, req.price_type)
    return {"yield": _s(y, 12), "yield_pct": _s(y * 100, 10), "price": _s(req.price), "price_type": req.price_type,
            "compounding_per_year": bond.frequency}


@router.put("/market-data")
def put_market_data(req: MarketObservationRequest):
    obs = MarketObservation(req.instrument_id, req.market_yield, req.observed_at or datetime.now(timezone.utc),
                            req.source, req.currency.strip().upper())
    status = assess(obs, datetime.now(timezone.utc))
    if status is DataStatus.INVALID:
        raise MarketDataError("Market observation rejected", [{
            "field": "observation", "message": "yield out of range, naive or future timestamp, or blank id/source"}])
    STORE.put(obs)
    return {"instrument_id": obs.instrument_id, "status": status.value, "observed_at": obs.observed_at.isoformat()}


@router.post("/analytics")
def analytics(req: AnalyticsRequest):
    bond, md = _bond_for(req)
    a = compute_analytics(bond, req.yield_shocks_bps)
    return {
        **({"market_data": md} if md else {}),
        "currency": bond.currency,
        "dirty_price": _s(a.dirty_price),
        "macaulay_duration": _s(a.macaulay_duration, 8),
        "modified_duration": _s(a.modified_duration, 8),
        "convexity": _s(a.convexity, 8),
        "dv01": _s(a.dv01),
        "yield_elasticity": _s(a.yield_elasticity, 8),
        "sensitivity": [
            {
                "shock_bps": p.shock_bps,
                "yield": _s(p.yield_, _R),
                "dirty_price": _s(p.dirty_price),
                "clean_price": _s(p.clean_price),
                "pct_change": _s(p.pct_change, 6),
                "approx_dirty_price": _s(p.approx_dirty_price),
            }
            for p in a.sensitivity
        ],
        # Shocks whose shifted yield leaves the valid domain (1 + y/m <= 0) are reported, not hidden.
        "skipped_shocks": [
            {"shock_bps": s, "reason": "shifted yield makes 1 + y/m non-positive"}
            for s in a.skipped_shocks_bps
        ],
    }


@router.post("/elasticity")
def elasticity(req: ElasticityRequest):
    q0, p0, eps = req.reference_demand, req.reference_price, req.elasticity
    pts = demand.demand_curve(q0, p0, eps, req.price_changes_pct)

    def row(p: demand.DemandPoint) -> dict:
        return {
            "price_change_pct": _s(p.price_change_pct, 4),
            "price": _s(p.price),
            "demand": _s(p.demand),
            "demand_change_pct": _s(p.demand_change_pct, 4),
            "revenue": _s(p.revenue),
        }

    return {
        "classification": demand.classify(eps),
        "disclaimer": demand.DISCLAIMER,
        "scenarios": [row(p) for p in pts],
        "current": row(demand.demand_at(q0, p0, eps, req.current_price)) if req.current_price else None,
    }


@router.post("/elasticity/estimate")
def elasticity_estimate(req: ElasticityEstimateRequest):
    """Fit epsilon from observed (price, quantity) pairs by log-log least squares."""
    try:
        est = demand.estimate_elasticity([o.price for o in req.observations], [o.quantity for o in req.observations])
    except ValueError as exc:
        raise BondValidationError("Cannot estimate elasticity", [{"field": "observations", "message": str(exc)}])
    return {
        "elasticity": _s(est.elasticity, 8),
        "std_error": None if est.std_error is None else _s(est.std_error, 8),
        "r_squared": _s(est.r_squared, 8),
        "reference_price": _s(est.reference_price, 8),
        "reference_demand": _s(est.reference_demand, 8),
        "n": est.n,
        "note": "Log-log OLS fit of the supplied observations; association, not causation.",
    }


@router.post("/fx/convert")
def fx_convert(req: FxConvertRequest):
    """Reporting-currency view of an existing valuation. Uses ONLY the supplied rate."""
    quote = validate_fx(req)
    out = convert_valuation(req.clean_price, req.dirty_price, req.accrued_interest, req.dv01, quote)
    return {
        "quote": {
            "source_currency": quote.source_currency,
            "target_currency": quote.target_currency,
            "rate": str(quote.rate),
            "rate_source": quote.rate_source,
            "rate_date": quote.rate_date.isoformat(),
            "note": "User-supplied rate; no live market data is used.",
        },
        "clean_price": _s(out.clean_price),
        "dirty_price": _s(out.dirty_price),
        "accrued_interest": _s(out.accrued_interest),
        "dv01": None if out.dv01 is None else _s(out.dv01),
    }

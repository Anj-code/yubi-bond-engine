"""Market-data boundary. Separate from pricing: the engine only ever sees a yield.

Supported workflow today: MANUAL entry (`ManualMarketData`). No live feed exists and
none is implied; a real provider would implement `MarketDataProvider`.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Protocol

from src.errors import EngineError


class MarketDataError(EngineError):
    code = "MARKET_DATA_ERROR"


class DataStatus(str, Enum):
    VALID = "VALID"
    STALE = "STALE"
    INVALID = "INVALID"


@dataclass(frozen=True)
class MarketObservation:
    instrument_id: str
    market_yield: Decimal          # annual nominal, decimal fraction
    observed_at: datetime          # must be timezone-aware
    source: str
    currency: str


class MarketDataProvider(Protocol):
    def get_yield(self, instrument_id: str) -> MarketObservation: ...


class ManualMarketData:
    """In-memory provider fed by values a user typed in."""

    def __init__(self) -> None:
        self._obs: dict[str, MarketObservation] = {}
        self._lock = threading.Lock()      # API handlers run in a thread pool

    def put(self, obs: MarketObservation) -> None:
        with self._lock:
            self._obs[obs.instrument_id] = obs

    def get_yield(self, instrument_id: str) -> MarketObservation:
        with self._lock:
            obs = self._obs.get(instrument_id)
        if obs is None:
            raise MarketDataError(f"no observation for instrument '{instrument_id}'",
                                  [{"field": "instrument_id", "message": "no market observation on file"}])
        return obs


def assess(obs: MarketObservation, now: datetime, max_age: timedelta = timedelta(days=1),
           min_yield: Decimal = Decimal("-0.05"), max_yield: Decimal = Decimal(1)) -> DataStatus:
    """INVALID: bad type/range/naive or future timestamp. STALE: older than max_age. Else VALID."""
    if not obs.market_yield.is_finite() or not min_yield <= obs.market_yield <= max_yield:
        return DataStatus.INVALID
    if obs.observed_at.tzinfo is None or now.tzinfo is None or obs.observed_at > now:
        return DataStatus.INVALID
    if not obs.instrument_id.strip() or not obs.source.strip():
        return DataStatus.INVALID
    return DataStatus.STALE if now - obs.observed_at > max_age else DataStatus.VALID


STORE = ManualMarketData()      # process-wide store fed by PUT /api/market-data


def resolve_market_yield(instrument_id: str, provider: MarketDataProvider | None = None,
                         now: datetime | None = None, max_age: timedelta = timedelta(days=1)):
    """Look up an instrument's yield and REFUSE to price from stale or invalid data."""
    obs = (provider or STORE).get_yield(instrument_id)
    status = assess(obs, now or datetime.now(timezone.utc), max_age)
    if status is not DataStatus.VALID:
        raise MarketDataError(f"market data for '{instrument_id}' is {status.value}",
                              [{"field": "instrument_id", "message": f"observation is {status.value}; submit a fresh one"}])
    return obs.market_yield, obs, status

from datetime import datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from src.services.market_data import (DataStatus, ManualMarketData, MarketDataError, MarketObservation, assess,
                                      resolve_market_yield)

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def obs(**kw):
    base = dict(instrument_id="IN0020230001", market_yield=D("0.0712"), observed_at=NOW - timedelta(hours=1),
                source="manual entry", currency="INR")
    return MarketObservation(**{**base, **kw})


def test_manual_provider_roundtrip_and_missing():
    p = ManualMarketData(); p.put(obs())
    assert p.get_yield("IN0020230001").market_yield == D("0.0712")
    with pytest.raises(MarketDataError):
        p.get_yield("UNKNOWN")


@pytest.mark.parametrize("o,status", [
    (obs(), DataStatus.VALID),
    (obs(observed_at=NOW - timedelta(days=3)), DataStatus.STALE),
    (obs(observed_at=NOW + timedelta(minutes=1)), DataStatus.INVALID),
    (obs(observed_at=datetime(2026, 12, 6, 11, 0)), DataStatus.INVALID),     # naive timestamp
    (obs(market_yield=D("NaN")), DataStatus.INVALID),
    (obs(market_yield=D("5")), DataStatus.INVALID),
    (obs(source=" "), DataStatus.INVALID),
])
def test_assess(o, status):
    assert assess(o, NOW) is status


def test_resolve_returns_yield_and_provenance_for_fresh_data():
    p = ManualMarketData(); p.put(obs())
    y, o, status = resolve_market_yield("IN0020230001", p, now=NOW)
    assert y == D("0.0712") and o.source == "manual entry" and status is DataStatus.VALID


@pytest.mark.parametrize("o", [obs(observed_at=NOW - timedelta(days=3)), obs(observed_at=NOW + timedelta(hours=1)),
                               obs(market_yield=D("NaN"))])
def test_resolve_refuses_stale_or_invalid_data(o):
    p = ManualMarketData(); p.put(o)
    with pytest.raises(MarketDataError):
        resolve_market_yield("IN0020230001", p, now=NOW)


def test_resolve_unknown_instrument():
    with pytest.raises(MarketDataError):
        resolve_market_yield("NOPE", ManualMarketData(), now=NOW)

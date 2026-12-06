import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from src.main import app  # noqa: E402

client = TestClient(app)
GOOD = dict(face_value="1000", coupon_rate="0.05", issue_date="2023-03-15",
            settlement_date="2026-12-06", maturity_date="2033-03-15",
            coupon_frequency=2, market_yield="0.06", day_count="ACT/ACT ISDA", currency="USD")


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_price_endpoint_and_identity():
    body = client.post("/api/price", json=GOOD).json()
    from decimal import Decimal as D
    assert D(body["clean_price"]) + D(body["accrued_interest"]) == D(body["dirty_price"])
    assert body["cashflows"][-1]["total"] == "1025.000000"
    assert client.post("/api/price", json=GOOD).json() == body


def test_analytics_endpoint():
    body = client.post("/api/analytics", json=GOOD).json()
    assert float(body["modified_duration"]) < float(body["macaulay_duration"])
    prices = [float(p["dirty_price"]) for p in body["sensitivity"]]
    assert prices == sorted(prices, reverse=True)


def test_elasticity_endpoint():
    body = client.post("/api/elasticity", json=dict(
        reference_price="100", reference_demand="1000", elasticity="1.5", current_price="90")).json()
    d = [float(s["demand"]) for s in body["scenarios"]]
    assert d == sorted(d, reverse=True) and body["current"] and "does not predict" in body["disclaimer"]


@pytest.mark.parametrize("over", [dict(coupon_frequency=3), dict(issue_date="2024-02-30"),
                                  dict(issue_date="2023-03-01"), dict(extra_field=1),
                                  dict(maturity_date="2023-01-01")])
def test_errors_use_one_envelope(over):
    r = client.post("/api/price", json={**GOOD, **over})
    assert r.status_code == 422
    err = r.json()["error"]
    assert {"code", "message", "details"} <= set(err) and err["details"]


def test_analytics_reports_skipped_shocks():
    body = client.post("/api/analytics", json={**GOOD, "coupon_frequency": 1, "market_yield": "0.01",
                                               "yield_shocks_bps": [-2000, -100, 0, 100]}).json()
    assert "skipped_shocks" in body and isinstance(body["skipped_shocks"], list)


def test_fx_endpoint_preserves_identity_and_echoes_provenance():
    price = client.post("/api/price", json=GOOD).json()
    body = client.post("/api/fx/convert", json=dict(
        source_currency="USD", target_currency="INR", rate="83.25", rate_source="manual", rate_date="2026-12-01",
        clean_price=price["clean_price"], dirty_price=price["dirty_price"], accrued_interest=price["accrued_interest"])).json()
    from decimal import Decimal as D
    assert D(body["clean_price"]) + D(body["accrued_interest"]) == D(body["dirty_price"])
    assert body["quote"]["rate_source"] == "manual" and "no live market data" in body["quote"]["note"].lower()


def test_currency_label_does_not_change_price():
    a = client.post("/api/price", json={**GOOD, "currency": "USD"}).json()
    b = client.post("/api/price", json={**GOOD, "currency": "INR"}).json()
    assert a["clean_price"] == b["clean_price"] and b["currency"] == "INR"


@pytest.mark.parametrize("path,payload", [
    ("/api/price", {**GOOD, "face_value": "NaN"}), ("/api/price", {**GOOD, "market_yield": "Infinity"}),
    ("/api/price", {**GOOD, "face_value": "1e400"}), ("/api/price", {k: v for k, v in GOOD.items() if k != "face_value"}),
    ("/api/elasticity", dict(reference_price="100", reference_demand="1000", elasticity="-1")),
    ("/api/elasticity", dict(reference_price="1e-30", reference_demand="1000", elasticity="1")),
    ("/api/fx/convert", dict(source_currency="USD")),
])
def test_adversarial_inputs_get_422_envelope_without_internals(path, payload):
    r = client.post(path, json=payload)
    assert r.status_code == 422
    text = r.text
    assert "Traceback" not in text and "src/" not in text and ".py" not in text
    assert set(r.json()["error"]) == {"code", "message", "details"}


def test_malformed_json_gets_envelope():
    r = client.post("/api/price", content="{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and "error" in r.json()


def test_settlement_at_maturity_and_before_issue_rejected():
    for s in ("2033-03-15", "2023-01-01"):
        assert client.post("/api/price", json={**GOOD, "settlement_date": s}).status_code == 422


def test_month_end_schedule_priced_through_api():
    r = client.post("/api/price", json={**GOOD, "issue_date": "2024-01-31", "maturity_date": "2024-04-30",
                                        "settlement_date": "2024-02-15", "coupon_frequency": 12})
    assert r.status_code == 200 and [c["payment_date"] for c in r.json()["cashflows"]] == ["2024-02-29", "2024-03-31", "2024-04-30"]


def test_static_frontend_served():
    assert client.get("/").status_code == 200 and client.get("/format.js").status_code == 200


def test_batch_isolates_bad_items():
    r = client.post("/api/price/batch", json={"bonds": [GOOD, {**GOOD, "issue_date": "2023-03-01"}, GOOD]})
    body = r.json()
    assert r.status_code == 200 and body["count"] == 3 and body["failed"] == 1
    assert [x["ok"] for x in body["results"]] == [True, False, True] and "cashflows" not in body["results"][0]["result"]


def test_batch_size_limit():
    assert client.post("/api/price/batch", json={"bonds": [GOOD] * 1001}).status_code == 422
    assert client.post("/api/price/batch", json={"bonds": []}).status_code == 422


def test_yield_endpoint_roundtrips_price():
    price = client.post("/api/price", json=GOOD).json()
    y = client.post("/api/yield", json={**{k: v for k, v in GOOD.items() if k != "market_yield"},
                                       "price": price["clean_price"], "price_type": "clean"}).json()
    assert abs(float(y["yield"]) - 0.06) < 1e-6


def test_market_data_drives_pricing_and_stale_data_is_refused():
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    assert client.put("/api/market-data", json=dict(instrument_id="T-FRESH", market_yield="0.06", source="desk",
                                                    observed_at=now.isoformat())).status_code == 200
    body = {k: v for k, v in GOOD.items() if k != "market_yield"}
    r = client.post("/api/price", json={**body, "instrument_id": "T-FRESH"}).json()
    assert r["market_data"]["source"] == "desk" and r["clean_price"] == client.post("/api/price", json=GOOD).json()["clean_price"]
    client.put("/api/market-data", json=dict(instrument_id="T-STALE", market_yield="0.06", source="desk",
                                             observed_at=(now - timedelta(days=5)).isoformat()))
    assert client.post("/api/price", json={**body, "instrument_id": "T-STALE"}).status_code == 422
    assert client.post("/api/price", json={**GOOD, "instrument_id": "T-FRESH"}).status_code == 422     # both given


def test_tenor_cap_returns_422_not_a_slow_request():
    r = client.post("/api/price", json={**GOOD, "issue_date": "0001-01-31", "settlement_date": "0001-01-31",
                                        "maturity_date": "9999-12-31", "coupon_frequency": 12})
    assert r.status_code == 422


def test_elasticity_estimate_endpoint():
    obs = [{"price": str(p), "quantity": str(round(1000 * (p / 100) ** -1.5, 6))} for p in (60, 80, 100, 120, 160)]
    body = client.post("/api/elasticity/estimate", json={"observations": obs}).json()
    assert abs(float(body["elasticity"]) - 1.5) < 1e-4 and float(body["r_squared"]) > 0.9999
    assert client.post("/api/elasticity/estimate", json={"observations": obs[:2]}).status_code == 422


def test_analytics_includes_yield_elasticity():
    body = client.post("/api/analytics", json=GOOD).json()
    assert abs(float(body["yield_elasticity"]) + float(body["modified_duration"]) * 0.06) < 1e-6

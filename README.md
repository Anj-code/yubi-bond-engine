# Yubi Bond Engine: Problem 1, High-Precision Bond Pricing Engine

Deterministic, exact-arithmetic (40-digit `Decimal`) fixed-rate bond pricing with day-count conventions, cash-flow schedules,
risk measures, yield solving, stored market data, batch/parallel pricing, FX display conversion and price-elasticity-of-demand modelling.

## One command

```bash
make run          # docker build + run: prices data/sample_bonds.json, runs invariant self-checks, benchmarks throughput, exits
```

Without Docker: `./run.sh` (venv + pinned deps + full test suite + the same demo). The demo itself needs only Python 3.12 and `pydantic`:
`python -m src.cli demo`. Exit code is non-zero if any self-check fails.

| Command | What it does |
|---|---|
| `make serve` | HTTP API + dashboard at http://localhost:8000 (`/docs` for OpenAPI) |
| `python -m src.cli price bonds.json --workers 4 --out out.json` | price your own JSON list (same fields as `POST /api/price`) in parallel |
| `make test` / `make bench` | pytest suite / benchmark with latency percentiles |

## Architecture

```
src/models/    Bond dataclass (stdlib) + Pydantic request schemas
src/services/  validator (business rules, caps), market_data (thread-safe store, freshness checks)
src/engine/    day_count → schedule → cashflows → pricing → analytics | yield_solver | batch | fx | elasticity
src/api/       FastAPI routes (thin);  src/main.py error envelope;  src/cli.py;  frontend/ static dashboard
```

**Valuation.** For `n` remaining coupons let `w` = fraction of the current coupon period still ahead of settlement
(a ratio of day-count measures inside one period). Cash flow `k` (0-based) is discounted over `w + k` coupon periods:
`PV = CF / (1 + y/m)^(w+k)`. This is the street/ICMA convention; a bond with coupon == yield prices at exactly par on every coupon date
(tested for 6 conventions × 4 frequencies × 3 calendars, error 3e-36). Zero-coupon bonds use `(1+y/m)^(m·t)` with a day-count `t`.

**Accrued interest.** ACT/ACT ICMA → `coupon × days(prev,settle)/days(prev,next)`; every other convention →
`face × rate × dcf(prev,settle)` (e.g. `face·rate·days/365` for ACT/365F). `Bond.accrual_method` overrides. Clean = dirty − accrued.

**Conventions:** ACT/365F, ACT/360, 30/360 US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA. Frequencies 1, 2, 4, 12. Bullet fixed-rate and zero-coupon bonds.

**Risk:** Macaulay, modified duration, convexity, DV01 (price loss per +1 bp), yield-elasticity of price, a yield-shock ladder with a second-order approximation.

**Yield from price:** `POST /api/yield`: safeguarded Newton with a bisection bracket, round-trip error < 1e-18 (tested across conventions).

**Market data:** `PUT /api/market-data` stores an observation; `POST /api/price` with `instrument_id` prices from it and refuses stale
(> 1 day), future-dated, naive-timestamp or out-of-range data. Provenance is echoed in the response.

**Elasticity:** `POST /api/elasticity` models demand `Q = Q0 (P/P0)^-ε`; `POST /api/elasticity/estimate` fits ε (with R² and standard error)
from observed (price, quantity) pairs by log-log least squares. Yield-elasticity of the bond price itself is returned by `/api/analytics`.

## Guarantees and limits

* **Deterministic:** every public engine function runs in a fully specified Decimal context (precision, rounding, exponent range, traps), so
  results do not depend on thread or caller settings (tested with a hostile ambient context and 16 threads).
* **Bounded work:** tenor ≤ 100 years, schedule ≤ 1,200 coupon dates (enforced in the validator *and* the schedule generator), batch ≤ 1,000 bonds, ≤ 101 shocks.
* **Errors** always use one envelope `{"error": {"code", "message", "details"}}`; no stack traces leak.
* **Rounding:** money is rounded half-even to 6 dp *for display only*. Sum of displayed PVs may differ from the displayed dirty price by up to ½ ulp per row.
* **Not supported (rejected with a clear error, never mispriced):** stub/odd first coupons, business-day adjustment and holiday calendars,
  amortising / callable / floating / perpetual bonds, curve discounting (one flat yield per bond), ex-coupon periods.
  Currency labels never change a price; FX conversion uses a caller-supplied rate only.

## Verification status (honest)

* Engine, CLI, batch and `python -m src.cli demo` were executed and passed in the build environment (417 engine/regression test cases).
* The FastAPI layer, Docker build and `pip install` of the pins could **not** be executed there (no network). The API tests in
  `tests/test_api.py` and the Pydantic-constraint tests in `tests/test_validation.py` are written but must be run once with `./run.sh`
  before submitting.
* Frontend uses Chart.js from a CDN (no integrity hash); without it the page degrades gracefully and all numbers stay available.

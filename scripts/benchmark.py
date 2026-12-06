"""Benchmark.  Run: python -m scripts.benchmark [--json]   (also: python -m src.cli benchmark)

Method: each workload gets WARMUP untimed calls, then N timed calls with time.perf_counter();
reports mean, median, p95, p99, standard deviation and ops/s (1/mean). The whole measurement is
repeated REPEATS times and the spread of the per-repeat medians is reported, so run-to-run noise is
visible. Engine only (no HTTP) unless stated; batch rows use the process pool in src.engine.batch.
"""
import json
import os
import platform
import statistics
import sys
import time
from datetime import date
from decimal import Decimal as D

from src.engine.analytics import compute_analytics
from src.engine.batch import price_many
from src.engine.cashflows import generate_cashflows
from src.engine.pricing import discount_factor, price_bond
from src.engine.schedule import build_schedule
from src.models.bond import Bond, DayCount

WARMUP, REPEATS = 20, 5


def bond(freq: int, years: int, dc: DayCount = DayCount.ACT_ACT_ISDA) -> Bond:
    return Bond(D(1000), D("0.05"), date(2024, 1, 15), date(2024, 3, 3), date(2024 + years, 1, 15),
                freq, D("0.06"), dc, "USD")


def legacy_pow_price(b: Bond):
    """One direct Decimal ** per cash flow (the pre-optimisation approach). Comparison only."""
    flows = generate_cashflows(b, build_schedule(b))
    return sum(cf.total * discount_factor(b.market_yield, b.frequency, cf.year_fraction) for cf in flows)


def bench(label, fn, n):
    for _ in range(WARMUP):
        fn()
    medians, allt = [], []
    for _ in range(REPEATS):
        t = []
        for _ in range(n):
            s = time.perf_counter()
            fn()
            t.append(time.perf_counter() - s)
        medians.append(statistics.median(t))
        allt += t
    allt.sort()
    mean = statistics.mean(allt)
    pct = lambda q: allt[min(len(allt) - 1, int(len(allt) * q))] * 1e3
    return {"workload": label, "iterations": n * REPEATS, "mean_ms": mean * 1e3, "median_ms": statistics.median(allt) * 1e3,
            "p95_ms": pct(0.95), "p99_ms": pct(0.99), "stdev_ms": statistics.stdev(allt) * 1e3,
            "median_spread_pct": (max(medians) - min(medians)) / statistics.median(medians) * 100,
            "throughput_per_s": 1 / mean}


def bench_batch(workers: int, n: int = 2000):
    pool = [bond(f, y) for f, y in ((2, 5), (4, 10), (1, 7), (12, 3))] * (n // 4)
    price_many(pool[:50], workers)      # warm-up (also spawns/touches the pool path)
    s = time.perf_counter()
    out = price_many(pool, workers)
    dt = time.perf_counter() - s
    assert all(x.ok for x in out)
    return {"workload": f"batch price, {len(pool)} mixed bonds, workers={workers}", "seconds": dt, "bonds_per_s": len(pool) / dt}


def environment():
    try:
        cpu = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
    except Exception:
        cpu = platform.processor() or "unknown"
    return {"python": platform.python_version(), "implementation": platform.python_implementation(),
            "platform": platform.platform(), "cpu": cpu, "logical_cpus": os.cpu_count(), "decimal_precision": 40,
            "decimal_backend": "libmpdec" if hasattr(__import__("decimal"), "__libmpdec_version__") else "pure-python",
            "warmup": WARMUP, "repeats": REPEATS}


def main(argv: list[str]) -> int:
    b5, b10, b30 = bond(2, 5), bond(4, 10), bond(12, 30)
    rows = [
        bench("price 5y semiannual (10 flows)", lambda: price_bond(b5), 400),
        bench("price 10y quarterly (40 flows)", lambda: price_bond(b10), 200),
        bench("price 30y monthly (360 flows)", lambda: price_bond(b30), 40),
        bench("price 100y monthly (1,200 flows, max)", lambda: price_bond(bond(12, 100)), 10),
        bench("analytics + 13-pt ladder, 10y qtr", lambda: compute_analytics(b10), 40),
        bench("[legacy pow] price 10y quarterly", lambda: legacy_pow_price(b10), 100),
        bench("[legacy pow] price 30y monthly", lambda: legacy_pow_price(b30), 20),
    ]
    cpus = os.cpu_count() or 1
    batch = [bench_batch(1)] + ([bench_batch(cpus)] if cpus > 1 else [])
    if "--json" in argv:
        print(json.dumps({"environment": environment(), "results": rows, "batch": batch}, indent=2))
        return 0
    print(json.dumps(environment(), indent=2))
    print(f"{'workload':<42}{'n':>6}{'mean ms':>10}{'median':>9}{'p95':>9}{'p99':>9}{'stdev':>9}{'spread%':>9}{'ops/s':>9}")
    for r in rows:
        print(f"{r['workload']:<42}{r['iterations']:>6}{r['mean_ms']:>10.3f}{r['median_ms']:>9.3f}{r['p95_ms']:>9.3f}"
              f"{r['p99_ms']:>9.3f}{r['stdev_ms']:>9.3f}{r['median_spread_pct']:>9.1f}{r['throughput_per_s']:>9.0f}")
    for r in batch:
        print(f"{r['workload']:<60} {r['seconds']:.2f}s  {r['bonds_per_s']:,.0f} bonds/s")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

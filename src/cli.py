"""Command line entry point.   python -m src.cli {demo | price FILE | serve | benchmark}

demo       price the bundled sample bonds, run self-checks, measure batch throughput, exit 0/1
price FILE price a JSON list of bond requests (same fields as POST /api/price) in parallel
serve      start the HTTP API + dashboard on :8000
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

from pydantic import ValidationError

from src.engine.analytics import compute_analytics
from src.engine.batch import price_many
from src.engine.context import BASE_CONTEXT, to_places
from src.engine.pricing import price_bond
from src.engine.schedule import coupon_dates
from src.engine.yield_solver import solve_yield
from src.errors import EngineError
from src.models.bond import Bond, DayCount
from src.models.schemas import BondRequest
from src.services.validator import validate_bond

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample_bonds.json"


def load_bonds(path: Path) -> list[tuple[str, Bond | str]]:
    """(name, Bond) or (name, error message). Bad entries are reported, never fatal."""
    out: list[tuple[str, Bond | str]] = []
    for i, raw in enumerate(json.loads(path.read_text())):
        name = str(raw.pop("name", f"bond[{i}]"))
        try:
            out.append((name, validate_bond(BondRequest(**raw))))
        except ValidationError as exc:
            out.append((name, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors())))
        except EngineError as exc:
            out.append((name, f"{exc.code}: " + "; ".join(d["message"] for d in exc.details or [{"message": exc.message}])))
    return out


def _fmt(x: Decimal | None, places: int = 4) -> str:
    return "-" if x is None else to_places(x, places)


def _table(rows: list[list[str]], header: list[str]) -> None:
    widths = [max(len(str(r[i])) for r in [header, *rows]) for i in range(len(header))]
    for r in [header, ["-" * w for w in widths], *rows]:
        print("  ".join(str(c).ljust(w) if i == 0 else str(c).rjust(w) for i, (c, w) in enumerate(zip(r, widths))))


def cmd_price(path: Path, workers: int, out: Path | None) -> int:
    loaded = load_bonds(path)
    good = [(n, b) for n, b in loaded if isinstance(b, Bond)]
    t0 = time.perf_counter()
    sums = price_many([b for _, b in good], workers, with_analytics=True)
    dt = time.perf_counter() - t0
    result = {id(b): s for (_, b), s in zip(good, sums)}
    rows, failures, records = [], [], []
    for n, b in loaded:
        s = result.get(id(b)) if isinstance(b, Bond) else None
        if s is not None and s.ok:
            rows.append([n[:46], _fmt(s.clean_price, 6), _fmt(s.dirty_price, 6), _fmt(s.accrued_interest, 6),
                         _fmt(s.modified_duration, 4), _fmt(s.dv01, 4)])
            records.append({"name": n, "ok": True, "clean": _fmt(s.clean_price, 6), "dirty": _fmt(s.dirty_price, 6),
                            "accrued": _fmt(s.accrued_interest, 6), "modified_duration": _fmt(s.modified_duration, 8),
                            "dv01": _fmt(s.dv01, 6)})
        else:
            msg = b if isinstance(b, str) else s.error
            failures.append((n, msg))
            records.append({"name": n, "ok": False, "error": msg})
    _table(rows, ["bond", "clean", "dirty", "accrued", "mod.dur", "DV01"])
    for n, msg in failures:
        print(f"\nREJECTED  {n}\n          {msg}")
    print(f"\n{len(rows)} priced / {len(failures)} rejected in {dt * 1000:.1f} ms (workers={workers})")
    if out:
        out.write_text(json.dumps(records, indent=2))
        print(f"wrote {out}")
    return 0


def _self_checks(good: list[tuple[str, Bond]]) -> list[tuple[str, bool, str]]:
    res = []
    # 1. par pricing: coupon == yield on every coupon date, every convention and frequency
    worst = Decimal(0)
    for dc in DayCount:
        for freq in (1, 2, 4, 12):
            iss, mat = date(2019, 8, 31), date(2029, 8, 31)
            for sd in coupon_dates(iss, mat, freq)[:-1]:
                b = Bond(Decimal(1000), Decimal("0.06"), iss, sd, mat, freq, Decimal("0.06"), dc, "USD")
                worst = max(worst, abs(price_bond(b).dirty_price - 1000))
    res.append(("par bond prices at par on every coupon date (6 conventions x 4 frequencies)", worst < Decimal("1e-30"),
                f"max |error| = {worst:.1e}"))
    # 2. yield round trip, 3. PV additivity, 4. determinism, 5. DV01 sign
    rt = Decimal(0)
    add = Decimal(0)
    det = True
    dv_ok = True
    for _, b in good:
        r = price_bond(b)
        rt = max(rt, abs(solve_yield(b, r.clean_price) - b.market_yield))
        with localcontext(BASE_CONTEXT):     # same precision as the engine, or the check itself rounds
            add = max(add, abs(sum((c.present_value for c in r.cashflows), Decimal(0)) - r.dirty_price))
        det &= price_bond(b).dirty_price == r.dirty_price
        dv_ok &= compute_analytics(b, []).dv01 > 0
    res.append(("price -> yield -> price round trip", rt < Decimal("1e-15"), f"max |dy| = {rt:.1e}"))
    res.append(("dirty price equals sum of present values", add < Decimal("1e-30"), f"max |diff| = {add:.1e}"))
    res.append(("pricing is deterministic", det, ""))
    res.append(("DV01 positive for every sample bond", dv_ok, ""))
    return res


def cmd_demo(workers: int) -> int:
    print("== Sample portfolio ==")
    cmd_price(SAMPLE, 1, None)
    good = [(n, b) for n, b in load_bonds(SAMPLE) if isinstance(b, Bond)]
    good = [(n, b) for (n, b), s in zip(good, price_many([b for _, b in good])) if s.ok]
    print("\n== Invariant self-checks ==")
    checks = _self_checks(good)
    for label, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {label} {detail}")
    print("\n== Batch throughput (exact 40-digit Decimal, bond + risk measures per item) ==")
    pool = [b for _, b in good] * 150
    base_t = None
    for w in sorted({1, max(1, min(workers, os.cpu_count() or 1))}):
        t0 = time.perf_counter()
        sums = price_many(pool, w, with_analytics=True)
        dt = time.perf_counter() - t0
        assert all(s.ok for s in sums)
        base_t = base_t or dt
        print(f"workers={w}: {len(pool)} bonds in {dt:.2f}s = {len(pool) / dt:,.0f} bonds/s (speedup x{base_t / dt:.2f})")
    return 0 if all(ok for _, ok, _ in checks) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.cli")
    sub = ap.add_subparsers(dest="cmd")
    d = sub.add_parser("demo")
    d.add_argument("--workers", type=int, default=os.cpu_count() or 1)
    p = sub.add_parser("price")
    p.add_argument("file", type=Path)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path)
    sub.add_parser("serve")
    sub.add_parser("benchmark")
    args = ap.parse_args(argv)
    cmd = args.cmd or "demo"
    if cmd == "serve":
        import uvicorn
        uvicorn.run("src.main:app", host="0.0.0.0", port=8000)
        return 0
    if cmd == "benchmark":
        from scripts import benchmark
        return benchmark.main([])
    if cmd == "price":
        return cmd_price(args.file, args.workers, args.out)
    return cmd_demo(getattr(args, "workers", os.cpu_count() or 1))


if __name__ == "__main__":
    sys.exit(main())

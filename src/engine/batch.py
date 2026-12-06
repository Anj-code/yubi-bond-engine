"""Batch pricing: the throughput path.

Pricing one bond is pure and CPU-bound (exact Decimal), so batches scale with processes, not
threads (the GIL serialises Decimal work). Each worker prices a chunk; failures are captured
per item so one bad bond never loses the rest of the batch.
"""
from __future__ import annotations

import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from decimal import Decimal

from src.engine.analytics import compute_analytics
from src.engine.pricing import price_bond
from src.errors import EngineError
from src.models.bond import Bond


@dataclass(frozen=True)
class Summary:
    ok: bool
    clean_price: Decimal | None = None
    dirty_price: Decimal | None = None
    accrued_interest: Decimal | None = None
    modified_duration: Decimal | None = None
    dv01: Decimal | None = None
    error: str | None = None


def price_summary(bond: Bond, with_analytics: bool = False) -> Summary:
    try:
        r = price_bond(bond)
        if with_analytics:
            a = compute_analytics(bond, [])
            return Summary(True, r.clean_price, r.dirty_price, r.accrued_interest, a.modified_duration, a.dv01)
        return Summary(True, r.clean_price, r.dirty_price, r.accrued_interest)
    except (EngineError, ArithmeticError, ValueError) as exc:
        return Summary(False, error=f"{type(exc).__name__}: {exc}")


def _chunk(args):
    bonds, with_analytics = args
    return [price_summary(b, with_analytics) for b in bonds]


def price_many(bonds: list[Bond], workers: int = 1, with_analytics: bool = False) -> list[Summary]:
    """Order-preserving. workers=1 runs in-process (no pool overhead)."""
    workers = max(1, min(workers, os.cpu_count() or 1))
    if workers == 1 or len(bonds) < 2 * workers:
        return [price_summary(b, with_analytics) for b in bonds]
    size = -(-len(bonds) // (workers * 4))
    chunks = [(bonds[i:i + size], with_analytics) for i in range(0, len(bonds), size)]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return [s for part in pool.map(_chunk, chunks) for s in part]

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from src.api.routes import router
from src.errors import EngineError

log = logging.getLogger("bond-engine")
app = FastAPI(title="Yubi Bond Engine", version="1.0.0")


def _envelope(code: str, message: str, details: list[dict]) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


@app.exception_handler(EngineError)
async def engine_error_handler(_: Request, exc: EngineError):
    return JSONResponse(status_code=422, content=_envelope(exc.code, exc.message, exc.details))


@app.exception_handler(RequestValidationError)
async def schema_error_handler(_: Request, exc: RequestValidationError):
    details = [
        {"field": ".".join(str(p) for p in e["loc"][1:]) or "body", "message": e["msg"]}
        for e in exc.errors()
    ]
    return JSONResponse(status_code=422, content=_envelope("INVALID_REQUEST", "Request failed schema validation", details))


@app.exception_handler(ArithmeticError)
async def numeric_error_handler(_: Request, exc: ArithmeticError):
    log.warning("numeric range error: %r", exc)
    return JSONResponse(status_code=422, content=_envelope(
        "NUMERIC_RANGE", "A calculation left the supported numeric range", []))


@app.exception_handler(Exception)
async def unexpected_error_handler(_: Request, exc: Exception):
    log.exception("unhandled error")  # full detail stays in server logs only
    return JSONResponse(status_code=500, content=_envelope(
        "INTERNAL_ERROR", "Unexpected server error", []))


app.include_router(router, prefix="/api")

_FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
if _FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")

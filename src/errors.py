"""Domain errors. Every one maps to the same JSON error envelope in main.py."""
from __future__ import annotations


class EngineError(Exception):
    code = "ENGINE_ERROR"

    def __init__(self, message: str, details: list[dict] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or []


class BondValidationError(EngineError):
    code = "INVALID_BOND_TERMS"


class UnsupportedScheduleError(EngineError):
    code = "UNSUPPORTED_SCHEDULE"

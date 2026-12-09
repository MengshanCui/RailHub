"""Small dependency-free contracts shared by adapters and execution."""
from __future__ import annotations

from typing import Any


class HarnessError(Exception):
    """An actionable, safe-to-display failure, never a raw provider exception."""

    def __init__(self, code: str, message: str, retryable: bool = False,
                 details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message,
                "retryable": self.retryable, "details": self.details}


TERMINAL_STATES = frozenset({"completed", "failed", "cancelled", "interrupted"})
OUTCOMES = frozenset({"answered", "insufficient_evidence", "needs_clarification", "partial"})

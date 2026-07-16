"""Domain error taxonomy (SPEC §8.1).

Tool code raises ToolError(code, message); str(exc) is "{CODE}: {message}",
which FastMCP surfaces to the host as isError: true with that text.
"""

from __future__ import annotations

from enum import Enum


class ErrorCode(str, Enum):
    VALIDATION_ERROR = "VALIDATION_ERROR"
    DUPLICATE_EMAIL = "DUPLICATE_EMAIL"
    NOT_FOUND = "NOT_FOUND"
    MANAGER_CYCLE = "MANAGER_CYCLE"
    READ_ONLY = "READ_ONLY"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ToolError(Exception):
    """Domain-level failure with a taxonomy code (SPEC §8.1)."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code.value}: {message}")

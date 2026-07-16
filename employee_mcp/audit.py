"""Audit logger — one JSON line per tool call, written to logs/audit.log and stderr.

Never stdout: stdout carries only JSON-RPC frames (SPEC §8.3).
"""

from __future__ import annotations

import functools
import json
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

from .errors import ErrorCode, ToolError

F = TypeVar("F", bound=Callable[..., Any])


def _mask_email(value: str) -> str:
    local, _, domain = value.partition("@")
    if not domain:
        return "***"
    masked_local = f"{local[0]}***" if local else "***"
    return f"{masked_local}@{domain}"


def summarize_args(args: dict[str, Any]) -> dict[str, Any]:
    """Compact, PII-light digest of tool arguments for the audit line (SPEC §8.3)."""
    summary: dict[str, Any] = {}
    for key, value in args.items():
        if value is None:
            continue
        if key == "email" and isinstance(value, str):
            summary[key] = _mask_email(value)
        elif key == "full_name":
            continue
        elif isinstance(value, (str, int, float, bool)):
            summary[key] = value
        elif isinstance(value, list):
            summary[key] = f"[{len(value)} items]"
    return summary


class AuditLogger:
    def __init__(self, log_path: Path) -> None:
        self._log_path = log_path
        self._log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(
        self,
        tool: str,
        args: dict[str, Any],
        status: str,
        latency_ms: float,
        error_code: str | None = None,
    ) -> None:
        record: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tool": tool,
            "args_summary": summarize_args(args),
            "status": status,
            "latency_ms": round(latency_ms, 2),
        }
        if error_code:
            record["code"] = error_code
        line = json.dumps(record)
        with self._log_path.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(line, file=sys.stderr)

    def wrap(self, tool_name: str, debug: bool) -> Callable[[F], F]:
        """Decorator: times the call, always emits one audit line, never lets an
        unexpected exception escape as a raw traceback (SPEC §8.1, §8.4)."""

        def decorator(fn: F) -> F:
            @functools.wraps(fn)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                start = time.perf_counter()
                try:
                    result = fn(*args, **kwargs)
                except ToolError as exc:
                    latency_ms = (time.perf_counter() - start) * 1000
                    self.log(tool_name, kwargs, "error", latency_ms, error_code=exc.code.value)
                    raise
                except Exception as exc:  # unexpected internal fault — never crash the server
                    latency_ms = (time.perf_counter() - start) * 1000
                    self.log(tool_name, kwargs, "error", latency_ms, error_code="INTERNAL_ERROR")
                    message = "an unexpected server error occurred"
                    if debug:
                        message = f"{message}:\n{traceback.format_exc()}"
                    raise ToolError(ErrorCode.INTERNAL_ERROR, message) from exc
                else:
                    latency_ms = (time.perf_counter() - start) * 1000
                    self.log(tool_name, kwargs, "ok", latency_ms)
                    return result

            return wrapper  # type: ignore[return-value]

        return decorator

"""Entrypoint: build the FastMCP server, register tools, run over stdio.

stdout is reserved for JSON-RPC frames — never print() here.
"""

from __future__ import annotations

import sys
import time
from typing import Any

from mcp.server.fastmcp import FastMCP

from .audit import AuditLogger
from .config import load_config
from .errors import ErrorCode, ToolError
from .service import EmployeeService
from .store import Store
from .tools import register_tools


class _AuditedFastMCP(FastMCP):
    """FastMCP validates tool arguments (types/enums) before our tool code runs,
    so a malformed call never reaches `audit.wrap`. This override guarantees the
    SPEC §10 "every call is logged" and "malformed args return VALIDATION_ERROR"
    scenarios hold even for that pre-validation failure path, without touching
    the success path (still fully handled by `audit.wrap` in tools.py)."""

    def __init__(self, *args: Any, audit: AuditLogger, **kwargs: Any) -> None:
        self._audit = audit
        super().__init__(*args, **kwargs)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        start = time.perf_counter()
        try:
            return await super().call_tool(name, arguments)
        except Exception as exc:
            detail = str(exc).removeprefix(f"Error executing tool {name}: ")
            if isinstance(exc.__cause__, ToolError):
                # already logged by audit.wrap inside the tool body — just drop the SDK's prefix
                raise type(exc)(detail) from exc.__cause__
            latency_ms = (time.perf_counter() - start) * 1000
            self._audit.log(name, arguments, "error", latency_ms, error_code=ErrorCode.VALIDATION_ERROR.value)
            raise type(exc)(f"{ErrorCode.VALIDATION_ERROR.value}: invalid arguments for {name}: {detail}") from exc


def _bootstrap() -> FastMCP:
    config = load_config()
    config.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
    store = Store(data_path=config.data_path, seed_path=config.seed_path)
    audit = AuditLogger(config.audit_log_path)
    service = EmployeeService(store, read_only=config.read_only)
    server = _AuditedFastMCP("employee", audit=audit)
    register_tools(server, service, audit, debug=config.debug)
    print(
        f"[employee-mcp] data_path={config.data_path} read_only={config.read_only} "
        f"debug={config.debug} employees_loaded={len(store.all())}",
        file=sys.stderr,
    )
    return server


mcp = _bootstrap()


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()

"""Environment-driven configuration (SPEC §5). No secrets — mode flags/paths only."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_ROOT.parent


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    data_path: Path
    seed_path: Path
    audit_log_path: Path
    read_only: bool
    debug: bool


def load_config() -> Config:
    """Read env vars once into a frozen Config. Safe to call multiple times (idempotent)."""
    data_path_raw = os.environ.get("EMP_MCP_DATA_PATH", "./data/employees.json")
    data_path = Path(data_path_raw)
    if not data_path.is_absolute():
        data_path = (REPO_ROOT / data_path).resolve()

    audit_path_raw = os.environ.get("EMP_MCP_AUDIT_PATH", "./logs/audit.log")
    audit_log_path = Path(audit_path_raw)
    if not audit_log_path.is_absolute():
        audit_log_path = (REPO_ROOT / audit_log_path).resolve()

    return Config(
        data_path=data_path,
        seed_path=REPO_ROOT / "data" / "employees.seed.json",
        audit_log_path=audit_log_path,
        read_only=_bool_env("EMP_MCP_READ_ONLY", False),
        debug=_bool_env("EMP_MCP_DEBUG", False),
    )

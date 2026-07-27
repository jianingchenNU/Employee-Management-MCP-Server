"""Transport-level smoke tests — exercises every SPEC §10 BDD scenario via an
in-process stdio ClientSession talking to a real `python -m employee_mcp.server`
subprocess. This is the evidence gate for MCP correctness (SPEC §0 rule 5):
passing here proves the protocol contract, not just "the code looks right".
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parent.parent

# Fixed, persistent location for every test's audit log output. All tests in
# this session share this one file (appended to, like the real server does)
# so the full audit trail of a test run is visible in one place afterward.
# It is cleared once per pytest session by _clear_audit_test_log() below, so
# each run's log fully replaces the previous run's rather than growing
# forever.
AUDIT_TEST_LOG = REPO_ROOT / "logs" / "audit_test.log"


@pytest.fixture(scope="session", autouse=True)
def _clear_audit_test_log():
    AUDIT_TEST_LOG.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_TEST_LOG.unlink(missing_ok=True)


def _run(coro):
    return asyncio.run(coro)


def _fresh_data_path(tmp_path: Path) -> Path:
    return tmp_path / "employees.json"


def _text(result) -> str:
    return result.content[0].text


def _json(result) -> dict:
    return json.loads(_text(result))


@asynccontextmanager
async def _session(data_path: Path, *, read_only: bool = False, debug: bool = False):
    env = os.environ.copy()
    env["EMP_MCP_DATA_PATH"] = str(data_path)
    env["EMP_MCP_AUDIT_PATH"] = str(AUDIT_TEST_LOG)
    env["EMP_MCP_READ_ONLY"] = "true" if read_only else "false"
    env["EMP_MCP_DEBUG"] = "true" if debug else "false"
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "employee_mcp.server"], cwd=str(REPO_ROOT), env=env
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


# -- Feature: Protocol handshake and discovery --------------------------------


def test_tools_list_discovery(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            tools = await session.list_tools()
            assert len(tools.tools) >= 6
            for t in tools.tools:
                assert t.description
                assert t.inputSchema

    _run(scenario())


# -- Feature: list_employees ---------------------------------------------------


def test_list_employees_filter_department_status(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("list_employees", {"department": "Engineering", "status": "active"})
            assert not r.isError
            data = _json(r)
            assert data["total_matched"] == len(data["employees"])
            assert data["total_matched"] == 5
            for e in data["employees"]:
                assert e["department"] == "Engineering"
                assert e["status"] == "active"

    _run(scenario())


def test_list_employees_limit_respected(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("list_employees", {"limit": 2})
            assert not r.isError
            data = _json(r)
            assert len(data["employees"]) <= 2
            assert data["total_matched"] == 14

    _run(scenario())


# -- Feature: get_employee -----------------------------------------------------


def test_get_employee_known_id(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("get_employee", {"employee_id": "EMP-007"})
            assert not r.isError
            assert _json(r)["full_name"] == "Priya Nair"

    _run(scenario())


def test_get_employee_unknown_id(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("get_employee", {"employee_id": "EMP-999"})
            assert r.isError
            assert "NOT_FOUND" in _text(r)

    _run(scenario())


# -- Feature: create_employee --------------------------------------------------


def test_create_employee_onboard(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool(
                "create_employee",
                {
                    "full_name": "Priya Kapoor",
                    "email": "priya.kapoor@acme.test",
                    "department": "Sales",
                    "title": "Account Executive",
                    "hire_date": "2026-07-15",
                    "location": "Mumbai",
                },
            )
            assert not r.isError
            data = _json(r)
            assert data["employee_id"].startswith("EMP-")
            assert data["status"] == "active"
            assert data["created_at"] and data["updated_at"]

    _run(scenario())


def test_create_employee_duplicate_email(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool(
                "create_employee",
                {
                    "full_name": "Someone Else",
                    "email": "asha.reddy@acme.test",
                    "department": "Sales",
                    "title": "Rep",
                    "hire_date": "2026-07-15",
                },
            )
            assert r.isError
            assert "DUPLICATE_EMAIL" in _text(r)

    _run(scenario())


def test_create_employee_invalid_department(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool(
                "create_employee",
                {
                    "full_name": "Someone New",
                    "email": "someone.new@acme.test",
                    "department": "Marketing",
                    "title": "Rep",
                    "hire_date": "2026-07-15",
                },
            )
            assert r.isError
            assert "VALIDATION_ERROR" in _text(r)

    _run(scenario())


def test_create_employee_unknown_manager(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool(
                "create_employee",
                {
                    "full_name": "New Report",
                    "email": "new.report@acme.test",
                    "department": "Sales",
                    "title": "Rep",
                    "hire_date": "2026-07-15",
                    "manager_id": "EMP-999",
                },
            )
            assert r.isError
            assert "NOT_FOUND" in _text(r)

    _run(scenario())


def test_create_employee_invalid_hire_date(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool(
                "create_employee",
                {
                    "full_name": "New Hire",
                    "email": "new.hire@acme.test",
                    "department": "Sales",
                    "title": "Rep",
                    "hire_date": "15-07-2026",
                },
            )
            assert r.isError
            assert "VALIDATION_ERROR" in _text(r)

    _run(scenario())


# -- Feature: update_employee --------------------------------------------------


def test_update_employee_promotion(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            before = _json(await session.call_tool("get_employee", {"employee_id": "EMP-008"}))
            r = await session.call_tool(
                "update_employee", {"employee_id": "EMP-008", "title": "Staff Software Engineer"}
            )
            assert not r.isError
            after = _json(r)
            assert after["title"] == "Staff Software Engineer"
            assert after["employee_id"] == before["employee_id"]
            assert after["created_at"] == before["created_at"]
            assert after["updated_at"] != before["updated_at"]

    _run(scenario())


def test_update_employee_manager_id_omitted_vs_explicit_null(tmp_path):
    """manager_id is the one update_employee field where omitting the key and
    sending an explicit `null` mean different things: omitted = leave as-is,
    null = clear the manager. That distinction only exists at the JSON-RPC
    boundary (Python can't tell "not passed" from "passed as None" once both
    collapse to the same default), so it has to be proven through a real
    MCP round-trip rather than a direct service.py call."""

    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            before = _json(await session.call_tool("get_employee", {"employee_id": "EMP-007"}))
            assert before["manager_id"] == "EMP-003"

            omitted = await session.call_tool(
                "update_employee", {"employee_id": "EMP-007", "title": "Staff Software Engineer"}
            )
            assert not omitted.isError
            assert _json(omitted)["manager_id"] == "EMP-003"

            cleared = await session.call_tool(
                "update_employee", {"employee_id": "EMP-007", "manager_id": None}
            )
            assert not cleared.isError
            assert _json(cleared)["manager_id"] is None

            after = _json(await session.call_tool("get_employee", {"employee_id": "EMP-007"}))
            assert after["manager_id"] is None

    _run(scenario())


def test_update_employee_manager_cycle(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("update_employee", {"employee_id": "EMP-001", "manager_id": "EMP-007"})
            assert r.isError
            assert "MANAGER_CYCLE" in _text(r)

    _run(scenario())


def test_update_employee_reactivation_blocked_by_email_collision(tmp_path):
    """Reactivating EMP-009 must re-check email uniqueness even though the
    call doesn't touch `email`: while EMP-009 was inactive, its old email was
    legally claimed by a new ACTIVE hire, so un-deactivating it would create
    two ACTIVE employees sharing one email.
    """

    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            before = _json(await session.call_tool("get_employee", {"employee_id": "EMP-009"}))
            reused_email = before["email"]

            deact = await session.call_tool("deactivate_employee", {"employee_id": "EMP-009"})
            assert not deact.isError

            created = await session.call_tool(
                "create_employee",
                {
                    "full_name": "New Claimant",
                    "email": reused_email,
                    "department": "Sales",
                    "title": "Rep",
                    "hire_date": "2026-07-15",
                },
            )
            assert not created.isError

            r = await session.call_tool("update_employee", {"employee_id": "EMP-009", "status": "active"})
            assert r.isError
            assert "DUPLICATE_EMAIL" in _text(r)

            after = _json(await session.call_tool("get_employee", {"employee_id": "EMP-009"}))
            assert after["status"] == "inactive"

    _run(scenario())


# -- Feature: deactivate_employee ----------------------------------------------


def test_deactivate_employee_soft_delete(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("deactivate_employee", {"employee_id": "EMP-009", "reason": "resignation"})
            assert not r.isError
            data = _json(r)
            assert data["previous_status"] == "active"
            assert data["new_status"] == "inactive"

            after = _json(await session.call_tool("get_employee", {"employee_id": "EMP-009"}))
            assert after["status"] == "inactive"

    _run(scenario())


# -- Feature: get_org_summary --------------------------------------------------


def test_org_summary_headcount_by_department(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("get_org_summary", {"group_by": "department"})
            assert not r.isError
            summary = _json(r)
            assert summary["total_employees"] == 14

            listing = _json(await session.call_tool("list_employees", {"limit": 100}))
            assert summary["total_employees"] == listing["total_matched"]

            active_listing = _json(await session.call_tool("list_employees", {"status": "active", "limit": 100}))
            assert summary["total_active"] == active_listing["total_matched"]

    _run(scenario())


# -- Feature: Read-only mode ---------------------------------------------------


def test_read_only_blocks_writes(tmp_path):
    data_path = _fresh_data_path(tmp_path)

    async def scenario():
        async with _session(data_path, read_only=True) as session:
            for tool, args in [
                (
                    "create_employee",
                    {
                        "full_name": "Blocked",
                        "email": "blocked@acme.test",
                        "department": "Sales",
                        "title": "Rep",
                        "hire_date": "2026-07-15",
                    },
                ),
                ("update_employee", {"employee_id": "EMP-008", "title": "Nope"}),
                ("deactivate_employee", {"employee_id": "EMP-009"}),
            ]:
                r = await session.call_tool(tool, args)
                assert r.isError
                assert "READ_ONLY" in _text(r)

    _run(scenario())

    data = json.loads(data_path.read_text())
    emp8 = next(e for e in data if e["employee_id"] == "EMP-008")
    assert emp8["title"] != "Nope"


# -- Feature: Robustness --------------------------------------------------------


def test_malformed_arguments_do_not_crash(tmp_path):
    async def scenario():
        async with _session(_fresh_data_path(tmp_path)) as session:
            r = await session.call_tool("get_employee", {"employee_id": 12345})
            assert r.isError
            assert "VALIDATION_ERROR" in _text(r)

            # server must still be alive and serving correctly afterward
            r2 = await session.call_tool("get_employee", {"employee_id": "EMP-001"})
            assert not r2.isError

    _run(scenario())


# -- Feature: Auditing -----------------------------------------------------------


def test_every_call_is_audited(tmp_path):
    data_path = _fresh_data_path(tmp_path)
    # A email unique to this test, so the matching audit line below can only
    # have come from this test's own create_employee call, even though the
    # log file is shared/appended-to across the whole test session.
    plaintext_email = "audit.test@acme.test"

    async def scenario():
        async with _session(data_path) as session:
            await session.call_tool("get_employee", {"employee_id": "EMP-001"})
            await session.call_tool("get_employee", {"employee_id": "EMP-999"})
            await session.call_tool(
                "create_employee",
                {
                    "full_name": "Audit Test",
                    "email": plaintext_email,
                    "department": "Sales",
                    "title": "Rep",
                    "hire_date": "2026-07-15",
                },
            )

    _run(scenario())

    records = [json.loads(line) for line in AUDIT_TEST_LOG.read_text(encoding="utf-8").splitlines()]

    # a) a success call for this test's get_employee(EMP-001) is present
    success = next(
        (
            r
            for r in records
            if r["tool"] == "get_employee" and r["status"] == "ok" and r["args_summary"].get("employee_id") == "EMP-001"
        ),
        None,
    )
    assert success is not None
    assert "timestamp" in success

    # b) a failure call for get_employee(EMP-999) carries the error taxonomy code
    failure = next(
        (
            r
            for r in records
            if r["tool"] == "get_employee" and r["status"] == "error" and r["args_summary"].get("employee_id") == "EMP-999"
        ),
        None,
    )
    assert failure is not None
    assert failure["code"] == "NOT_FOUND"

    # c) this test's create_employee audit line masks the email local part
    create = next(
        (
            r
            for r in records
            if r["tool"] == "create_employee" and r["args_summary"].get("email") == "a***@acme.test"
        ),
        None,
    )
    assert create is not None
    assert plaintext_email not in json.dumps(create)

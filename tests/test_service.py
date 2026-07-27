"""In-process unit tests for EmployeeService business rules — no MCP transport,
no subprocess. These exercise service.py directly so cycle-detection and
email-uniqueness edge cases can be covered cheaply; transport-level proof
stays the job of tests/test_smoke.py.

Calls to update_employee use keyword arguments throughout: manager_id is the
one field where `None` and "omitted" are different requests (None clears the
manager; omitting it — passing UNSET — leaves it as-is), so positional calls
that leave manager_id as a bare `None` would silently clear it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from employee_mcp.errors import ErrorCode, ToolError
from employee_mcp.models import Department
from employee_mcp.sentinel import UNSET
from employee_mcp.service import EmployeeService
from employee_mcp.store import Store

REPO_ROOT = Path(__file__).resolve().parent.parent
SEED_PATH = REPO_ROOT / "data" / "employees.seed.json"


def _make_service(tmp_path: Path) -> EmployeeService:
    store = Store(data_path=tmp_path / "employees.json", seed_path=SEED_PATH)
    return EmployeeService(store, read_only=False)


def _update(service: EmployeeService, employee_id: str, **fields):
    """update_employee with every field defaulting to "leave unchanged"."""
    params = dict(
        full_name=None,
        email=None,
        department=None,
        title=None,
        location=None,
        manager_id=UNSET,
        status=None,
        skills=None,
    )
    params.update(fields)
    return service.update_employee(employee_id, **params)


# Manager-cycle detection

def test_manager_self_reference_is_a_cycle(tmp_path):
    service = _make_service(tmp_path)
    with pytest.raises(ToolError) as exc_info:
        _update(service, "EMP-007", manager_id="EMP-007")
    assert exc_info.value.code == ErrorCode.MANAGER_CYCLE


def test_manager_deep_chain_cycle_is_detected(tmp_path):
    # Seed chain: EMP-002 (root) -> EMP-004 -> EMP-009. Pointing the root's
    # manager at its own report three levels down must be caught by walking
    # the chain upward, not just checking the immediate manager.
    service = _make_service(tmp_path)
    with pytest.raises(ToolError) as exc_info:
        _update(service, "EMP-002", manager_id="EMP-009")
    assert exc_info.value.code == ErrorCode.MANAGER_CYCLE


def test_manager_change_without_cycle_succeeds(tmp_path):
    service = _make_service(tmp_path)
    updated = _update(service, "EMP-014", manager_id="EMP-005")
    assert updated.manager_id == "EMP-005"


def test_manager_unknown_id_is_not_found(tmp_path):
    service = _make_service(tmp_path)
    with pytest.raises(ToolError) as exc_info:
        _update(service, "EMP-007", manager_id="EMP-999")
    assert exc_info.value.code == ErrorCode.NOT_FOUND


def test_manager_id_omitted_leaves_existing_manager_unchanged(tmp_path):
    service = _make_service(tmp_path)
    before = service.get_employee("EMP-007")
    assert before.manager_id == "EMP-003"

    updated = _update(service, "EMP-007", title="Staff Software Engineer")
    assert updated.manager_id == "EMP-003"


def test_manager_id_explicit_null_clears_it(tmp_path):
    service = _make_service(tmp_path)
    before = service.get_employee("EMP-007")
    assert before.manager_id == "EMP-003"

    updated = _update(service, "EMP-007", manager_id=None)
    assert updated.manager_id is None


# Email-uniqueness rules

def test_email_uniqueness_is_case_insensitive(tmp_path):
    service = _make_service(tmp_path)
    with pytest.raises(ToolError) as exc_info:
        service.create_employee(
            "Someone Else",
            "ASHA.REDDY@ACME.TEST",
            Department.SALES,
            "Rep",
            "2026-07-15",
            None,
            None,
            None,
        )
    assert exc_info.value.code == ErrorCode.DUPLICATE_EMAIL


def test_two_inactive_employees_can_share_an_email(tmp_path):
    service = _make_service(tmp_path)
    # EMP-012 is inactive in the seed. Deactivate EMP-007 too, then point its
    # email at EMP-012's — both being inactive, this must be allowed.
    service.deactivate_employee("EMP-007", None)
    emp_012 = service.get_employee("EMP-012")

    updated = _update(service, "EMP-007", email=emp_012.email)
    assert updated.email == emp_012.email


def test_update_email_to_its_own_current_value_is_not_a_conflict(tmp_path):
    service = _make_service(tmp_path)
    employee = service.get_employee("EMP-008")
    updated = _update(service, "EMP-008", email=employee.email.upper())
    assert updated.email == employee.email.upper()


def test_reactivating_after_email_was_claimed_by_another_active_employee_fails(tmp_path):
    service = _make_service(tmp_path)
    reused_email = service.get_employee("EMP-009").email

    service.deactivate_employee("EMP-009", None)
    service.create_employee(
        "New Claimant", reused_email, Department.SALES, "Rep", "2026-07-15", None, None, None
    )

    with pytest.raises(ToolError) as exc_info:
        _update(service, "EMP-009", status="active")
    assert exc_info.value.code == ErrorCode.DUPLICATE_EMAIL

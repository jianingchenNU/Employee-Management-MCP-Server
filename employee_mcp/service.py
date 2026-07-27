"""Business rules: filtering, lookup, aggregation, and write-side validation (SPEC §6.3)."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from .errors import ErrorCode, ToolError
from .models import Department, Employee, EmployeeSummary, GroupBy, Status
from .sentinel import UNSET, Unset
from .store import Store

DEFAULT_LIST_LIMIT = 20
MAX_LIST_LIMIT = 100

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_HIRE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EmployeeService:
    def __init__(self, store: Store, read_only: bool) -> None:
        self._store = store
        self._read_only = read_only

    def list_employees(
        self,
        department: Department | None,
        status: Status | None,
        location: str | None,
        query: str | None,
        limit: int,
    ) -> tuple[list[EmployeeSummary], int]:
        effective_limit = min(max(limit, 1), MAX_LIST_LIMIT)

        matches = self._store.all()
        if department is not None:
            matches = [e for e in matches if e.department == department]
        if status is not None:
            matches = [e for e in matches if e.status == status]
        if location:
            loc_lower = location.lower()
            matches = [e for e in matches if (e.location or "").lower() == loc_lower]
        if query:
            q_lower = query.lower()
            matches = [
                e
                for e in matches
                if q_lower in e.full_name.lower() or q_lower in e.email.lower()
            ]

        total_matched = len(matches)
        summaries = [
            EmployeeSummary(
                employee_id=e.employee_id,
                full_name=e.full_name,
                email=e.email,
                department=e.department,
                title=e.title,
                status=e.status,
                location=e.location,
            )
            for e in matches[:effective_limit]
        ]
        return summaries, total_matched

    def get_employee(self, employee_id: str) -> Employee:
        employee = self._store.get(employee_id)
        if employee is None:
            raise ToolError(ErrorCode.NOT_FOUND, f"no employee with id {employee_id}")
        return employee

    def get_org_summary(self, group_by: GroupBy) -> dict:
        employees = self._store.all()
        groups: dict[str, int] = {}
        for e in employees:
            if group_by == GroupBy.DEPARTMENT:
                key = e.department.value
            elif group_by == GroupBy.STATUS:
                key = e.status.value
            else:
                key = e.location or "Unknown"
            groups[key] = groups.get(key, 0) + 1

        total_active = sum(1 for e in employees if e.status == Status.ACTIVE)
        return {
            "group_by": group_by.value,
            "groups": groups,
            "total_active": total_active,
            "total_employees": len(employees),
        }

    # -- write-side helpers -------------------------------------------------

    def _check_writable(self) -> None:
        if self._read_only:
            raise ToolError(ErrorCode.READ_ONLY, "server is in read-only mode; writes are disabled")

    def _validate_full_name(self, full_name: str) -> str:
        stripped = full_name.strip()
        if len(stripped) < 2:
            raise ToolError(ErrorCode.VALIDATION_ERROR, "full_name must be at least 2 characters")
        return stripped

    def _validate_email_format(self, email: str) -> None:
        if not _EMAIL_RE.match(email):
            raise ToolError(ErrorCode.VALIDATION_ERROR, f"invalid email format: {email}")

    def _validate_hire_date(self, hire_date: str) -> None:
        if not _HIRE_DATE_RE.match(hire_date):
            raise ToolError(ErrorCode.VALIDATION_ERROR, f"invalid hire_date, expected YYYY-MM-DD: {hire_date}")
        try:
            datetime.strptime(hire_date, "%Y-%m-%d")
        except ValueError as exc:
            raise ToolError(ErrorCode.VALIDATION_ERROR, f"invalid hire_date, expected YYYY-MM-DD: {hire_date}") from exc

    def _check_email_unique(self, email: str, exclude_id: str | None) -> None:
        email_lower = email.lower()
        for e in self._store.all():
            if e.employee_id == exclude_id:
                continue
            if e.status == Status.ACTIVE and e.email.lower() == email_lower:
                raise ToolError(
                    ErrorCode.DUPLICATE_EMAIL,
                    f"email already in use by an active employee: {email}",
                )

    def _check_manager_exists(self, manager_id: str) -> None:
        if not self._store.exists(manager_id):
            raise ToolError(
                ErrorCode.NOT_FOUND, f"manager_id does not reference an existing employee: {manager_id}"
            )

    def _check_no_cycle(self, employee_id: str, new_manager_id: str) -> None:
        """Walk the chain upward from new_manager_id; reaching employee_id means a cycle (SPEC T4)."""
        current: str | None = new_manager_id
        visited: set[str] = set()
        while current is not None:
            if current == employee_id:
                raise ToolError(
                    ErrorCode.MANAGER_CYCLE,
                    f"setting manager_id to {new_manager_id} would create a circular manager chain",
                )
            if current in visited:
                break
            visited.add(current)
            manager = self._store.get(current)
            current = manager.manager_id if manager else None

    # -- write operations -----------------------------------------------------

    def create_employee(
        self,
        full_name: str,
        email: str,
        department: Department,
        title: str,
        hire_date: str,
        location: str | None,
        manager_id: str | None,
        skills: list[str] | None,
    ) -> Employee:
        self._check_writable()
        full_name = self._validate_full_name(full_name)
        self._validate_email_format(email)
        self._validate_hire_date(hire_date)
        self._check_email_unique(email, exclude_id=None)
        if manager_id is not None:
            self._check_manager_exists(manager_id)

        now = _now_iso()
        employee = Employee(
            employee_id=self._store.next_employee_id(),
            full_name=full_name,
            email=email,
            department=department,
            title=title,
            location=location,
            manager_id=manager_id,
            status=Status.ACTIVE,
            hire_date=hire_date,
            skills=skills or [],
            created_at=now,
            updated_at=now,
        )
        self._store.upsert(employee)
        return employee

    def update_employee(
        self,
        employee_id: str,
        full_name: str | None,
        email: str | None,
        department: Department | None,
        title: str | None,
        location: str | None,
        manager_id: str | None | Unset,
        status: Status | None,
        skills: list[str] | None,
    ) -> Employee:
        self._check_writable()
        employee = self.get_employee(employee_id)

        # A status transition into ACTIVE (reactivation) must re-validate email
        # uniqueness even when email itself isn't part of this call: the record
        # may have kept its old email while inactive, during which another
        # employee could legally have claimed that same email as ACTIVE.
        reactivating = status is not None and status == Status.ACTIVE and employee.status != Status.ACTIVE

        changed = False
        if full_name is not None:
            employee.full_name = self._validate_full_name(full_name)
            changed = True
        if email is not None:
            self._validate_email_format(email)
        if email is not None or reactivating:
            self._check_email_unique(email if email is not None else employee.email, exclude_id=employee_id)
        if email is not None:
            employee.email = email
            changed = True
        if department is not None:
            employee.department = department
            changed = True
        if title is not None:
            employee.title = title
            changed = True
        if location is not None:
            employee.location = location
            changed = True
        if manager_id is not UNSET:
            if manager_id is None:
                employee.manager_id = None
            else:
                self._check_manager_exists(manager_id)
                self._check_no_cycle(employee_id, manager_id)
                employee.manager_id = manager_id
            changed = True
        if status is not None:
            employee.status = status
            changed = True
        if skills is not None:
            employee.skills = skills
            changed = True

        if changed:
            employee.updated_at = _now_iso()
            self._store.upsert(employee)
        return employee

    def deactivate_employee(self, employee_id: str, reason: str | None) -> dict:
        self._check_writable()
        employee = self.get_employee(employee_id)
        previous_status = employee.status.value

        if employee.status != Status.INACTIVE:
            employee.status = Status.INACTIVE
            employee.updated_at = _now_iso()
            self._store.upsert(employee)

        return {
            "employee_id": employee_id,
            "previous_status": previous_status,
            "new_status": Status.INACTIVE.value,
        }

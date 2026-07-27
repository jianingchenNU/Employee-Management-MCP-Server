"""The 6 MCP tools — thin wrappers over `service`, registered against a FastMCP instance.

Each is decorated with the audit-logging wrapper so every call (success or
failure) emits exactly one line to logs/audit.log, and domain failures surface
to the host as isError: true via ToolError (SPEC §7).
"""

from __future__ import annotations

from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from .audit import AuditLogger
from .models import Department, EmployeeSummary, GroupBy, Status
from .sentinel import UNSET, Unset
from .service import EmployeeService


def register_tools(
    mcp: FastMCP,
    service: EmployeeService,
    audit: AuditLogger,
    debug: bool,
) -> None:
    @mcp.tool()
    @audit.wrap("list_employees", debug)
    def list_employees(
        department: Annotated[
            Department | None,
            Field(default=None, description="Filter to one department, e.g. 'Engineering'."),
        ] = None,
        status: Annotated[
            Status | None,
            Field(default=None, description="Filter to one status: active, inactive, or on_leave."),
        ] = None,
        location: Annotated[
            str | None,
            Field(default=None, description="Filter to an exact location (case-insensitive), e.g. 'Bengaluru'."),
        ] = None,
        query: Annotated[
            str | None,
            Field(default=None, description="Case-insensitive substring match over full_name and email."),
        ] = None,
        limit: Annotated[
            int,
            Field(default=20, ge=1, description="Max results to return. Default 20; values above 100 are clamped to 100."),
        ] = 20,
    ) -> dict:
        """List staff / show employees / who works in a department / find active engineers — return employees matching optional filters.

        When NOT to use: if you already have a specific employee_id, use get_employee instead.
        """
        summaries, total_matched = service.list_employees(department, status, location, query, limit)
        return {
            "employees": [s.model_dump(mode="json") for s in summaries],
            "total_matched": total_matched,
        }

    @mcp.tool()
    @audit.wrap("get_employee", debug)
    def get_employee(
        employee_id: Annotated[str, Field(description="The employee_id to fetch, e.g. 'EMP-007'.")],
    ) -> dict:
        """Look up employee / show full profile for EMP-... / details of employee X — fetch a single employee by ID.

        When NOT to use: for browsing/filtering many employees, use list_employees instead.
        """
        employee = service.get_employee(employee_id)
        return employee.model_dump(mode="json")

    @mcp.tool()
    @audit.wrap("get_org_summary", debug)
    def get_org_summary(
        group_by: Annotated[
            GroupBy,
            Field(default=GroupBy.DEPARTMENT, description="Dimension to aggregate headcount by."),
        ] = GroupBy.DEPARTMENT,
    ) -> dict:
        """Headcount / how many employees by department / org snapshot — aggregate employee counts for reporting.

        When NOT to use: to see individual employee records, use list_employees instead.
        """
        return service.get_org_summary(group_by)

    @mcp.tool()
    @audit.wrap("create_employee", debug)
    def create_employee(
        full_name: Annotated[str, Field(min_length=2, description="Employee's full name, e.g. 'Priya Kapoor'.")],
        email: Annotated[str, Field(description="Work email, must be unique among active employees.")],
        department: Annotated[Department, Field(description="One of the five supported departments.")],
        title: Annotated[str, Field(description="Job title, e.g. 'Account Executive'.")],
        hire_date: Annotated[str, Field(description="ISO date YYYY-MM-DD.")],
        location: Annotated[
            str | None, Field(default=None, description="Optional office / city, e.g. 'Mumbai'.")
        ] = None,
        manager_id: Annotated[
            str | None, Field(default=None, description="Optional employee_id of the manager; must already exist.")
        ] = None,
        skills: Annotated[
            list[str] | None, Field(default=None, description="Optional skill tags, e.g. ['python', 'sales'].")
        ] = None,
    ) -> dict:
        """Onboard new hire / add employee / create a record for someone — create a new employee record.

        employee_id, created_at, and updated_at are server-generated and cannot be supplied.
        When NOT to use: to change an existing employee's fields, use update_employee instead.
        """
        employee = service.create_employee(
            full_name, email, department, title, hire_date, location, manager_id, skills
        )
        return employee.model_dump(mode="json")

    @mcp.tool()
    @audit.wrap("update_employee", debug)
    def update_employee(
        employee_id: Annotated[str, Field(description="The employee_id to update, e.g. 'EMP-008'.")],
        full_name: Annotated[str | None, Field(default=None, description="New full name, if changing.")] = None,
        email: Annotated[str | None, Field(default=None, description="New email, if changing.")] = None,
        department: Annotated[
            Department | None, Field(default=None, description="New department, if changing.")
        ] = None,
        title: Annotated[str | None, Field(default=None, description="New job title, if changing.")] = None,
        location: Annotated[str | None, Field(default=None, description="New location, if changing.")] = None,
        manager_id: Annotated[
            str | None | Unset,
            Field(
                default=UNSET,
                description=(
                    "New manager's employee_id, if changing. Omit this field entirely to leave the "
                    "manager unchanged. Pass null explicitly to remove the manager and make this "
                    "employee top-level. A non-null value must reference an existing employee and "
                    "must not create a cycle."
                ),
            ),
        ] = UNSET,
        status: Annotated[
            Status | None, Field(default=None, description="New status, if changing.")
        ] = None,
        skills: Annotated[
            list[str] | None, Field(default=None, description="Replacement skill tag list, if changing.")
        ] = None,
    ) -> dict:
        """Update title / change department / correct email for EMP-... — partial update of mutable employee fields.

        Only the fields you provide are changed; employee_id and created_at are immutable.
        manager_id is the one exception to "omitted means unchanged": pass it as null to
        explicitly clear the manager (promote to top-level), or omit it to leave it as-is.
        When NOT to use: to deactivate/offboard someone, use deactivate_employee instead.
        """
        employee = service.update_employee(
            employee_id, full_name, email, department, title, location, manager_id, status, skills
        )
        return employee.model_dump(mode="json")

    @mcp.tool()
    @audit.wrap("deactivate_employee", debug)
    def deactivate_employee(
        employee_id: Annotated[str, Field(description="The employee_id to deactivate, e.g. 'EMP-009'.")],
        reason: Annotated[
            str | None, Field(default=None, description="Optional free-text reason, recorded in the audit log.")
        ] = None,
    ) -> dict:
        """Offboard / deactivate / mark as left or resigned — soft-delete by setting status to inactive.

        The record remains retrievable via get_employee afterward. Calling this on an
        already-inactive employee succeeds idempotently (previous_status == new_status).
        When NOT to use: to change other fields, use update_employee instead.
        """
        return service.deactivate_employee(employee_id, reason)

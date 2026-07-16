"""Employee domain model and shared enums — single source of truth (SPEC §4.2)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Department(str, Enum):
    ENGINEERING = "Engineering"
    HR = "HR"
    FINANCE = "Finance"
    SALES = "Sales"
    OPERATIONS = "Operations"


class Status(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ON_LEAVE = "on_leave"


class GroupBy(str, Enum):
    DEPARTMENT = "department"
    STATUS = "status"
    LOCATION = "location"


class Employee(BaseModel):
    employee_id: str
    full_name: str = Field(min_length=2)
    email: str
    department: Department
    title: str
    location: str | None = None
    manager_id: str | None = None
    status: Status = Status.ACTIVE
    hire_date: str
    skills: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class EmployeeSummary(BaseModel):
    employee_id: str
    full_name: str
    email: str
    department: Department
    title: str
    status: Status
    location: str | None = None

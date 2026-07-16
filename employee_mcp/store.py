"""JSON file repository: load seed on first run, in-memory index, atomic persist (SPEC §6.4)."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .models import Employee


class Store:
    """In-memory employee list backed by a JSON file, with an id -> Employee index."""

    def __init__(self, data_path: Path, seed_path: Path) -> None:
        self._data_path = data_path
        self._seed_path = seed_path
        self._employees: dict[str, Employee] = {}
        self._load()

    def _load(self) -> None:
        self._data_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._data_path.exists():
            shutil.copyfile(self._seed_path, self._data_path)

        raw = json.loads(self._data_path.read_text(encoding="utf-8"))
        employees = [Employee.model_validate(item) for item in raw]
        self._employees = {emp.employee_id: emp for emp in employees}

    def persist(self) -> None:
        """Atomic write-back: write to a temp file then os.replace over the target."""
        payload = [emp.model_dump(mode="json") for emp in self._employees.values()]
        tmp_path = self._data_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(tmp_path, self._data_path)

    def all(self) -> list[Employee]:
        return list(self._employees.values())

    def get(self, employee_id: str) -> Employee | None:
        return self._employees.get(employee_id)

    def exists(self, employee_id: str) -> bool:
        return employee_id in self._employees

    def upsert(self, employee: Employee) -> None:
        self._employees[employee.employee_id] = employee
        self.persist()

    def next_employee_id(self) -> str:
        max_n = 0
        for emp_id in self._employees:
            try:
                n = int(emp_id.removeprefix("EMP-"))
            except ValueError:
                continue
            max_n = max(max_n, n)
        return f"EMP-{max_n + 1:03d}"

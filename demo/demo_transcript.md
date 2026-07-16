# Demo transcript — Employee MCP Server

Captured via an in-process stdio `mcp.ClientSession` talking to a real `python -m employee_mcp.server` subprocess (the same mechanism `tests/test_smoke.py` uses), against a fresh copy of the seed dataset. Three flows (search/list, create, org summary) plus one intentional failure path (duplicate email), per SPEC §11.3.

### 0. Handshake & discovery

`initialize()` -> server `employee`; `tools/list` -> 6 tools: list_employees, get_employee, get_org_summary, create_employee, update_employee, deactivate_employee.

### 1. Flow — search/list

**Call:** `list_employees(department="Engineering", status="active")`

**Result:**
```json
{
  "employees": [
    {
      "employee_id": "EMP-001",
      "full_name": "Asha Reddy",
      "email": "asha.reddy@acme.test",
      "department": "Engineering",
      "title": "VP Engineering",
      "status": "active",
      "location": "Bengaluru"
    },
    {
      "employee_id": "EMP-003",
      "full_name": "Meera Iyer",
      "email": "meera.iyer@acme.test",
      "department": "Engineering",
      "title": "Engineering Manager",
      "status": "active",
      "location": "Bengaluru"
    },
    {
      "employee_id": "EMP-007",
      "full_name": "Priya Nair",
      "email": "priya.nair@acme.test",
      "department": "Engineering",
      "title": "Software Engineer II",
      "status": "active",
      "location": "Bengaluru"
    },
    {
      "employee_id": "EMP-008",
      "full_name": "Wei Zhang",
      "email": "wei.zhang@acme.test",
      "department": "Engineering",
      "title": "Senior Software Engineer",
      "status": "active",
      "location": "Singapore"
    },
    {
      "employee_id": "EMP-013",
      "full_name": "Yuki Tanaka",
      "email": "yuki.tanaka@acme.test",
      "department": "Engineering",
      "title": "DevOps Engineer",
      "status": "active",
      "location": "Tokyo"
    }
  ],
  "total_matched": 5
}
```

### 2. Flow — create (onboarding)

**Call:** `create_employee(full_name="Priya Kapoor", email="priya.kapoor@acme.test", department="Sales", title="Account Executive", hire_date="2026-07-15", location="Mumbai")`

**Result:**
```json
{
  "employee_id": "EMP-015",
  "full_name": "Priya Kapoor",
  "email": "priya.kapoor@acme.test",
  "department": "Sales",
  "title": "Account Executive",
  "location": "Mumbai",
  "manager_id": null,
  "status": "active",
  "hire_date": "2026-07-15",
  "skills": [],
  "created_at": "2026-07-15T14:30:18Z",
  "updated_at": "2026-07-15T14:30:18Z"
}
```

### 3. Flow — org summary

**Call:** `get_org_summary(group_by="department")`

**Result:**
```json
{
  "group_by": "department",
  "groups": {
    "Engineering": 5,
    "Operations": 2,
    "Sales": 4,
    "HR": 2,
    "Finance": 2
  },
  "total_active": 13,
  "total_employees": 15
}
```
(Now shows 15 total employees — the create from flow 2 is reflected.)

### 4. Failure path — duplicate email

**Call:** `create_employee(..., email="asha.reddy@acme.test")` — already used by active employee EMP-001 (Asha Reddy) in the seed data.

**Result:** `isError: True`
```
DUPLICATE_EMAIL: email already in use by an active employee: asha.reddy@acme.test
```

### 5. Corresponding logs/audit.log lines

One line per tool call above (4 calls -> 4 lines), each `status: "ok"` except the last (`status: "error"`, `code: "DUPLICATE_EMAIL"`). Email local-parts are masked; full names are omitted from the digest.

```
{"timestamp": "2026-07-15T14:30:18Z", "tool": "list_employees", "args_summary": {"department": "Engineering", "status": "active", "limit": 20}, "status": "ok", "latency_ms": 0.03}
{"timestamp": "2026-07-15T14:30:18Z", "tool": "create_employee", "args_summary": {"email": "p***@acme.test", "department": "Sales", "title": "Account Executive", "hire_date": "2026-07-15", "location": "Mumbai"}, "status": "ok", "latency_ms": 1.45}
{"timestamp": "2026-07-15T14:30:18Z", "tool": "get_org_summary", "args_summary": {"group_by": "department"}, "status": "ok", "latency_ms": 0.01}
{"timestamp": "2026-07-15T14:30:18Z", "tool": "create_employee", "args_summary": {"email": "a***@acme.test", "department": "Engineering", "title": "Engineer", "hire_date": "2026-07-15"}, "status": "error", "latency_ms": 0.03, "code": "DUPLICATE_EMAIL"}
```

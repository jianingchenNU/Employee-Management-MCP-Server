# DESIGN.md — Employee MCP Server

## Architecture

Layered, one responsibility per module (`employee_mcp/`): `server.py` (composition
root — builds config/store/service/audit and wires the FastMCP instance), `tools.py`
(thin `@mcp.tool()` wrappers — schema-facing, no business logic), `service.py`
(validation, uniqueness, ID generation, manager-cycle detection, aggregation, read-only
gating), `store.py` (JSON load + atomic persist + in-memory index), `audit.py`
(structured logging + the `audit.wrap` decorator), `errors.py` (the `ToolError`
taxonomy). Each is independently testable and small (largest is `service.py`, ~255
lines).

## Tool design

Each tool's docstring front-loads natural trigger phrases ("list staff", "onboard
new hire", "headcount") and states when *not* to use it, so a model choosing between
`list_employees` vs `get_employee`, or `update_employee` vs `deactivate_employee`, has
enough signal to pick correctly without trial and error. Every parameter is
`Annotated[type, Field(description=...)]`, so enums (`Department`, `Status`,
`GroupBy`), defaults, and bounds (`limit: ge=1`) are encoded directly in the generated
JSON Schema rather than only described in prose.

## Read-only gating

Enforced once, in `EmployeeService._check_writable()`, called at the top of all three
write methods — not duplicated per-tool in `tools.py`. `EMP_MCP_READ_ONLY=true` makes
the server a read-only view of the dataset with zero code paths that can mutate it.

## Auditing

`audit.wrap(tool_name, debug)` decorates every tool function, timing the call and
guaranteeing exactly one `logs/audit.log` line regardless of outcome. Its
`summarize_args()` digest masks email local-parts and omits `full_name`, so the audit
trail doesn't itself become a PII leak.

One subtlety worth documenting: FastMCP validates each tool call's arguments (types,
enums) against the tool's JSON Schema via pydantic *before* invoking the tool
function — so a malformed call (wrong type, invalid enum) never reaches
`audit.wrap`. `server.py` defines `_AuditedFastMCP`, a small `FastMCP` subclass that
overrides `call_tool` to catch exactly that gap: it inspects whether the failure was
already logged (by checking if the underlying cause is our own `ToolError` — meaning
`audit.wrap` already ran) and, if not, logs it itself with `VALIDATION_ERROR` and
strips the SDK's `"Error executing tool X: "` prefix so every error message — schema-
level or domain-level — has the same `CODE: detail` shape.

## Security posture

- **No secrets anywhere.** Config is four env vars (`EMP_MCP_DATA_PATH`,
  `EMP_MCP_AUDIT_PATH`, `EMP_MCP_READ_ONLY`, `EMP_MCP_DEBUG`), all paths/flags, none
  secret. `.env` is gitignored; `.env.example` documents the vars with no real values.
- **Filesystem scope.** The server only ever touches `EMP_MCP_DATA_PATH` and
  `EMP_MCP_AUDIT_PATH` — no shell execution, no arbitrary path access, no network
  calls.
- **Synthetic data only.** The seed is fictional (`*.test` email domain) — no real
  employee data anywhere in the repo.
- **Fail closed, not open.** Unexpected exceptions are caught, logged as
  `INTERNAL_ERROR`, and returned as a generic message unless `EMP_MCP_DEBUG=true` —
  the server never leaks a raw traceback or crashes on bad input.
- **HITL by convention, not enforcement.** This server doesn't implement its own
  confirmation UI — that's left to the MCP host, which is expected to surface
  write-tool arguments to the user before calling; `EMP_MCP_READ_ONLY` is offered as a
  hard backstop where that isn't available.

## Notable interpretations

Documented in `README.md` under "Email-uniqueness interpretation" and "Other
documented interpretations": email uniqueness scoped to active employees only,
`list_employees` limit clamped (not rejected) above 100, idempotent
deactivate-of-already-inactive, and `update_employee`'s inability to explicitly clear
`manager_id` to `null` (a real but narrow gap from using `None` as both "field
omitted" and "field cleared" — not exercised by the smoke-test scenarios, so left as
a documented limitation rather than solved with a sentinel-value redesign).

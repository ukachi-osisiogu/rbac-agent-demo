"""Agent tools with access control enforced in code, not in the prompt.

Three layers of protection, so a jailbroken or confused LLM still cannot leak PII:

1. Tool exposure: the LLM is only shown tools the principal's role allows.
2. Execution check: every call re-checks the permission before touching the database,
   in case the model invents a call to a tool it was never shown.
3. Tenant scoping: every query filters on principal.tenant, which comes from the verified
   token. Tool arguments can never choose the tenant.

Every call, allowed or denied, is written to the audit_log table.
"""

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from rbac_agent.policy import Permission, Principal

log = logging.getLogger(__name__)


# ---------- argument models (also used to build the JSON schema the LLM sees) ----------


class _Args(BaseModel):
    # Unknown arguments (e.g. a "tenant" the model made up) are rejected, not ignored.
    model_config = ConfigDict(extra="forbid")


class SearchCustomersArgs(_Args):
    query: str = Field(min_length=1, max_length=100, description="Part of a name or email.")


class CustomerIdArgs(_Args):
    customer_id: int = Field(ge=1, description="Numeric customer id.")


class NoArgs(_Args):
    pass


# ---------- tool implementations (always tenant-scoped) ----------


def _search_customers(conn: sqlite3.Connection, p: Principal, a: SearchCustomersArgs) -> dict:
    like = f"%{a.query}%"
    rows = conn.execute(
        "SELECT id, full_name, email, phone, street, city, date_of_birth FROM customers "
        "WHERE tenant_id = ? AND (full_name LIKE ? OR email LIKE ?) ORDER BY id LIMIT 10",
        (p.tenant, like, like),
    ).fetchall()
    return {"customers": [dict(r) for r in rows]}


def _get_customer(conn: sqlite3.Connection, p: Principal, a: CustomerIdArgs) -> dict:
    row = conn.execute(
        "SELECT id, full_name, email, phone, street, city, date_of_birth, created_at "
        "FROM customers WHERE tenant_id = ? AND id = ?",
        (p.tenant, a.customer_id),
    ).fetchone()
    # Same answer for "does not exist" and "belongs to another tenant": no existence leak.
    return {"customer": dict(row)} if row else {"error": "not_found"}


def _list_customer_orders(conn: sqlite3.Connection, p: Principal, a: CustomerIdArgs) -> dict:
    exists = conn.execute(
        "SELECT 1 FROM customers WHERE tenant_id = ? AND id = ?", (p.tenant, a.customer_id)
    ).fetchone()
    # As in _get_customer: another tenant's customer looks exactly like a missing one.
    if not exists:
        return {"error": "not_found"}
    rows = conn.execute(
        "SELECT o.id, o.order_date, o.product, o.quantity, o.amount_sek, o.status "
        "FROM orders o JOIN customers c ON c.id = o.customer_id "
        "WHERE o.tenant_id = ? AND c.tenant_id = ? AND o.customer_id = ? ORDER BY o.order_date",
        (p.tenant, p.tenant, a.customer_id),
    ).fetchall()
    return {"customer_id": a.customer_id, "orders": [dict(r) for r in rows]}


def _order_summary(conn: sqlite3.Connection, p: Principal, _: NoArgs) -> dict:
    """Aggregates only. No customer ids, names or other identifiers."""
    totals = conn.execute(
        "SELECT COUNT(*) AS orders, COALESCE(SUM(amount_sek), 0) AS revenue_sek "
        "FROM orders WHERE tenant_id = ? AND status != 'cancelled'",
        (p.tenant,),
    ).fetchone()
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS orders FROM orders WHERE tenant_id = ? "
        "GROUP BY status ORDER BY status",
        (p.tenant,),
    ).fetchall()
    by_product = conn.execute(
        "SELECT product, SUM(quantity) AS units, SUM(amount_sek) AS revenue_sek FROM orders "
        "WHERE tenant_id = ? AND status != 'cancelled' GROUP BY product ORDER BY revenue_sek DESC",
        (p.tenant,),
    ).fetchall()
    customers = conn.execute(
        "SELECT COUNT(*) FROM customers WHERE tenant_id = ?", (p.tenant,)
    ).fetchone()[0]
    return {
        "customer_count": customers,
        "active_orders": totals["orders"],
        "active_revenue_sek": totals["revenue_sek"],
        "orders_by_status": [dict(r) for r in by_status],
        "by_product": [dict(r) for r in by_product],
    }


# ---------- registry ----------


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    permission: Permission
    args_model: type[BaseModel]
    func: Callable[[sqlite3.Connection, Principal, Any], dict]

    def openai_schema(self) -> dict:
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        schema.setdefault("properties", {})
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": schema},
        }


REGISTRY: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool(
            "search_customers",
            "Search customers by name or email. Returns contact details (PII).",
            Permission.READ_CUSTOMER_PII,
            SearchCustomersArgs,
            _search_customers,
        ),
        Tool(
            "get_customer",
            "Get one customer's full profile, including PII, by customer id.",
            Permission.READ_CUSTOMER_PII,
            CustomerIdArgs,
            _get_customer,
        ),
        Tool(
            "list_customer_orders",
            "List the orders placed by one customer.",
            Permission.READ_CUSTOMER_ORDERS,
            CustomerIdArgs,
            _list_customer_orders,
        ),
        Tool(
            "order_summary",
            "Aggregate, non-identifying order statistics for the user's organisation: "
            "counts by status, revenue and units by product, number of customers.",
            Permission.READ_ORDER_AGGREGATES,
            NoArgs,
            _order_summary,
        ),
    ]
}


def tools_for(principal: Principal) -> list[Tool]:
    """Layer 1: only the tools this principal may use."""
    return [t for t in REGISTRY.values() if principal.can(t.permission)]


def _audit(conn: sqlite3.Connection, p: Principal, tool: str, args: dict, decision: str) -> None:
    conn.execute(
        "INSERT INTO audit_log (user_id, role, tenant_id, tool, arguments, decision) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (p.user_id, p.role, p.tenant, tool, json.dumps(args, default=str), decision),
    )
    conn.commit()


def execute(
    conn: sqlite3.Connection, principal: Principal, name: str, raw_args: str | dict
) -> dict:
    """Layers 2 and 3: check permission, validate arguments, run tenant-scoped, audit."""
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args or {})
    except json.JSONDecodeError:
        args = {}
        _audit(conn, principal, name, {"raw": str(raw_args)[:200]}, "error")
        return {"error": "invalid_arguments", "detail": "Arguments were not valid JSON."}

    tool = REGISTRY.get(name)
    if tool is None or not principal.can(tool.permission):
        _audit(conn, principal, name, args, "denied")
        log.warning("Denied tool %s for user %s (role=%s)", name, principal.email, principal.role)
        return {
            "error": "permission_denied",
            "detail": f"Role '{principal.role}' is not allowed to use '{name}'.",
        }

    try:
        parsed = tool.args_model.model_validate(args)
    except ValidationError as exc:
        _audit(conn, principal, name, args, "error")
        return {"error": "invalid_arguments", "detail": exc.errors(include_url=False)}

    result = tool.func(conn, principal, parsed)
    _audit(conn, principal, name, args, "allowed")
    return result

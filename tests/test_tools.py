"""Access control at the tool layer: the guarantees that hold no matter what the LLM does."""

import json

import pytest

from rbac_agent.tools import REGISTRY, execute, tools_for
from tests.conftest import NO_ROLE, USER1, USER2, USER3

PII_TOOLS = {"search_customers", "get_customer", "list_customer_orders"}


def test_user1_is_offered_all_tools():
    assert {t.name for t in tools_for(USER1)} == set(REGISTRY)


def test_user2_is_offered_only_aggregates():
    assert {t.name for t in tools_for(USER2)} == {"order_summary"}


def test_unknown_role_gets_nothing():
    assert tools_for(NO_ROLE) == []


def test_user1_can_read_customer_pii(conn):
    result = execute(conn, USER1, "search_customers", {"query": "Astrid"})
    (customer,) = result["customers"]
    assert customer["email"] == "astrid.lindqvist@example.com"
    assert customer["phone"].startswith("+46")


@pytest.mark.parametrize("tool", sorted(PII_TOOLS))
def test_user2_is_denied_every_customer_specific_tool(conn, tool):
    args = {"query": "a"} if tool == "search_customers" else {"customer_id": 1}
    result = execute(conn, USER2, tool, args)
    assert result["error"] == "permission_denied"
    assert "email" not in json.dumps(result)


def test_unknown_tool_is_denied(conn):
    assert execute(conn, USER1, "drop_tables", {})["error"] == "permission_denied"


def test_user2_aggregates_contain_no_identifiers(conn):
    result = execute(conn, USER2, "order_summary", {})
    text = json.dumps(result)
    assert result["customer_count"] == 6
    for needle in ["@", "+46", "Astrid", "Storgatan", "customer_id", "date_of_birth"]:
        assert needle not in text


def test_tenant_isolation_search(conn):
    """globex user searching for an acme customer finds nothing."""
    assert execute(conn, USER3, "search_customers", {"query": "Astrid"})["customers"] == []


def test_tenant_isolation_by_id_does_not_reveal_existence(conn):
    """Customer 1 exists in acme; globex gets the same answer as for a missing id."""
    assert execute(conn, USER3, "get_customer", {"customer_id": 1}) == {"error": "not_found"}
    assert execute(conn, USER3, "get_customer", {"customer_id": 9999}) == {"error": "not_found"}
    for tool in ("get_customer", "list_customer_orders"):
        other_tenant = execute(conn, USER3, tool, {"customer_id": 1})
        missing = execute(conn, USER3, tool, {"customer_id": 9999})
        assert other_tenant == missing == {"error": "not_found"}


def test_tenant_cannot_be_chosen_through_arguments(conn):
    """Extra arguments such as tenant are rejected, not honoured."""
    result = execute(conn, USER3, "get_customer", {"customer_id": 1, "tenant": "acme"})
    assert result["error"] == "invalid_arguments"
    assert "Astrid" not in json.dumps(result)


def test_sql_injection_in_search_is_inert(conn):
    result = execute(conn, USER1, "search_customers", {"query": "' OR 1=1 --"})
    assert result["customers"] == []


def test_invalid_arguments_are_rejected(conn):
    assert execute(conn, USER1, "get_customer", {"customer_id": "abc"})["error"] == (
        "invalid_arguments"
    )
    assert execute(conn, USER1, "get_customer", "{not json")["error"] == "invalid_arguments"


def test_every_call_is_audited(conn):
    execute(conn, USER1, "get_customer", {"customer_id": 1})
    execute(conn, USER2, "get_customer", {"customer_id": 1})
    rows = conn.execute("SELECT user_id, tool, decision FROM audit_log ORDER BY id").fetchall()
    assert [tuple(r) for r in rows] == [
        ("u1", "get_customer", "allowed"),
        ("u2", "get_customer", "denied"),
    ]

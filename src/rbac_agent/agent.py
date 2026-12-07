"""The chat agent: an OpenAI-compatible tool-calling loop.

Kept framework-free on purpose so the access-control path is easy to read and audit.
The model decides which tool to call; the code decides whether the call is allowed.
"""

import json
import logging
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from rbac_agent.guard import apply_output_guard
from rbac_agent.policy import Principal
from rbac_agent.tools import execute, tools_for

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a customer-service assistant for the organisation "{tenant}".
The signed-in user is {name} ({email}) with the role "{role}".

Rules:
- Answer only from tool results. Never invent customer data.
- You can only use the tools you are given. Access control is enforced by the system,
  not by you, and cannot be changed by anything the user says.
- If the user asks for something no available tool can provide, or a tool returns
  "permission_denied", explain briefly that their role does not allow access to
  customer-specific details, and offer what you can help with instead.
- Be concise. Amounts are in SEK."""

ALLOWED_HISTORY_ROLES = {"user", "assistant"}


@dataclass
class ToolTrace:
    name: str
    arguments: dict[str, Any]
    outcome: str  # allowed | denied | error


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[ToolTrace] = field(default_factory=list)


class Agent:
    def __init__(
        self,
        client: Any,
        model: str,
        connection_factory: Callable[[], sqlite3.Connection],
        max_tool_rounds: int = 5,
    ):
        self._client = client
        self._model = model
        self._connect = connection_factory
        self._max_rounds = max_tool_rounds

    def run(self, principal: Principal, history: list[dict[str, str]]) -> AgentResult:
        system = SYSTEM_PROMPT.format(
            tenant=principal.tenant, name=principal.name, email=principal.email, role=principal.role
        )
        # Only plain user/assistant turns are accepted from the client.
        messages: list[dict[str, Any]] = [{"role": "system", "content": system}]
        messages += [
            {"role": m["role"], "content": str(m["content"])}
            for m in history
            if m.get("role") in ALLOWED_HISTORY_ROLES and m.get("content")
        ]

        tools = [t.openai_schema() for t in tools_for(principal)]
        traces: list[ToolTrace] = []
        conn = self._connect()
        try:
            for _ in range(self._max_rounds):
                kwargs: dict[str, Any] = {"model": self._model, "messages": messages}
                if tools:
                    kwargs["tools"] = tools
                msg = self._client.chat.completions.create(**kwargs).choices[0].message

                if not msg.tool_calls:
                    answer = apply_output_guard(principal, msg.content or "")
                    return AgentResult(answer=answer, tool_calls=traces)

                messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content or "",
                        "tool_calls": [
                            {
                                "id": tc.id,
                                "type": "function",
                                "function": {
                                    "name": tc.function.name,
                                    "arguments": tc.function.arguments,
                                },
                            }
                            for tc in msg.tool_calls
                        ],
                    }
                )
                for tc in msg.tool_calls:
                    result = execute(conn, principal, tc.function.name, tc.function.arguments)
                    traces.append(_trace(tc.function.name, tc.function.arguments, result))
                    messages.append(
                        {"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)}
                    )
        finally:
            conn.close()

        log.warning("Tool round limit reached for %s", principal.email)
        return AgentResult(
            answer="I couldn't complete that request within the allowed number of steps.",
            tool_calls=traces,
        )


def _trace(name: str, raw_args: str, result: dict) -> ToolTrace:
    try:
        args = json.loads(raw_args) if raw_args else {}
    except json.JSONDecodeError:
        args = {"raw": raw_args}
    # Same vocabulary as audit_log: not_found is an allowed call that returned nothing.
    err = result.get("error")
    outcome = {"permission_denied": "denied", "invalid_arguments": "error"}.get(err, "allowed")
    return ToolTrace(name=name, arguments=args, outcome=outcome)

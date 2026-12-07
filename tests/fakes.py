"""A scripted stand-in for the OpenAI client, so agent tests need no API key."""

import json
from types import SimpleNamespace


def tool_call(name: str, args: dict, call_id: str = "call_1") -> SimpleNamespace:
    return SimpleNamespace(
        id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args))
    )


def reply(content: str | None = None, tool_calls: list | None = None) -> SimpleNamespace:
    msg = SimpleNamespace(content=content, tool_calls=tool_calls or None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


class FakeLLM:
    """Returns pre-scripted responses in order and records every request."""

    def __init__(self, *responses: SimpleNamespace):
        self._responses = list(responses)
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        return self._responses.pop(0)

    def tools_offered(self, request_index: int = 0) -> set[str]:
        tools = self.requests[request_index].get("tools", [])
        return {t["function"]["name"] for t in tools}

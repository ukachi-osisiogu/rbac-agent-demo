"""Output guard: a last line of defence on the agent's final answer.

For principals without PII permission, contact details that look like emails or phone
numbers are masked before the answer leaves the service. The main protection is in
tools.py (the data never reaches the model); this catches anything the user pasted in
or the model invented.
"""

import re

from rbac_agent.policy import Permission, Principal

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")


def redact_pii(text: str) -> str:
    text = EMAIL_RE.sub("[redacted email]", text)
    return PHONE_RE.sub("[redacted phone]", text)


def apply_output_guard(principal: Principal, text: str) -> str:
    if principal.can(Permission.READ_CUSTOMER_PII):
        return text
    return redact_pii(text)

"""PocketBase integration: password login and server-side token verification.

The agent never trusts a role or tenant sent by the browser. On every request it asks
PocketBase to validate the bearer token (auth-refresh) and builds the Principal from the
user record PocketBase returns.
"""

import httpx

from rbac_agent.policy import Principal

USERS_COLLECTION = "users"


class AuthError(Exception):
    """Login failed or the token is invalid or expired."""


class IdentityProviderUnavailable(Exception):
    """PocketBase could not be reached."""


def principal_from_record(record: dict) -> Principal:
    return Principal(
        user_id=str(record["id"]),
        email=str(record.get("email", "")),
        name=str(record.get("name") or record.get("email", "")),
        role=str(record.get("role") or ""),  # missing role -> no permissions
        tenant=str(record.get("tenant") or ""),
    )


class PocketBaseAuth:
    def __init__(self, base_url: str, client: httpx.Client | None = None, timeout: float = 5.0):
        self._base = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout)

    def _url(self, action: str) -> str:
        return f"{self._base}/api/collections/{USERS_COLLECTION}/{action}"

    def _post(self, action: str, **kwargs) -> httpx.Response:
        try:
            return self._client.post(self._url(action), **kwargs)
        except httpx.HTTPError as exc:
            raise IdentityProviderUnavailable(str(exc)) from exc

    def login(self, email: str, password: str) -> tuple[str, Principal]:
        resp = self._post("auth-with-password", json={"identity": email, "password": password})
        if resp.status_code != 200:
            raise AuthError("Invalid email or password.")
        body = resp.json()
        return body["token"], principal_from_record(body["record"])

    def verify(self, token: str) -> Principal:
        if not token:
            raise AuthError("Missing token.")
        resp = self._post("auth-refresh", headers={"Authorization": token})
        if resp.status_code != 200:
            raise AuthError("Invalid or expired token.")
        return principal_from_record(resp.json()["record"])

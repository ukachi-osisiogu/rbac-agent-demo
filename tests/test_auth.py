"""PocketBase client, tested against a simulated PocketBase API."""

import httpx
import pytest

from rbac_agent.auth import AuthError, IdentityProviderUnavailable, PocketBaseAuth

RECORD = {
    "id": "abc123",
    "email": "user2@acme.test",
    "name": "Mock User 2",
    "role": "support_basic",
    "tenant": "acme",
}


def fake_pocketbase(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path == "/api/collections/users/auth-with-password":
        body = request.content
        if b"right-password" in body:
            return httpx.Response(200, json={"token": "tok-123", "record": RECORD})
        return httpx.Response(400, json={"message": "Failed to authenticate."})
    if path == "/api/collections/users/auth-refresh":
        if request.headers.get("Authorization") == "tok-123":
            return httpx.Response(200, json={"token": "tok-456", "record": RECORD})
        return httpx.Response(401, json={"message": "invalid token"})
    return httpx.Response(404)


@pytest.fixture
def auth() -> PocketBaseAuth:
    client = httpx.Client(transport=httpx.MockTransport(fake_pocketbase))
    return PocketBaseAuth("http://pb:8090", client=client)


def test_login_returns_token_and_principal(auth):
    token, p = auth.login("user2@acme.test", "right-password")
    assert token == "tok-123"
    assert (p.role, p.tenant) == ("support_basic", "acme")


def test_login_rejects_bad_password(auth):
    with pytest.raises(AuthError):
        auth.login("user2@acme.test", "wrong")


def test_verify_builds_principal_from_provider_record(auth):
    p = auth.verify("tok-123")
    assert p.user_id == "abc123" and p.role == "support_basic"


@pytest.mark.parametrize("token", ["", "forged-token"])
def test_verify_rejects_missing_or_bad_token(auth, token):
    with pytest.raises(AuthError):
        auth.verify(token)


def test_unreachable_provider_is_reported():
    def boom(request):
        raise httpx.ConnectError("refused")

    auth = PocketBaseAuth(
        "http://pb:8090", client=httpx.Client(transport=httpx.MockTransport(boom))
    )
    with pytest.raises(IdentityProviderUnavailable):
        auth.verify("tok-123")

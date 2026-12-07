"""FastAPI service: login, identity, chat endpoint and the static chat UI."""

import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any, Literal

import openai
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from rbac_agent import db
from rbac_agent.agent import Agent
from rbac_agent.auth import AuthError, IdentityProviderUnavailable, PocketBaseAuth
from rbac_agent.config import Settings, get_settings
from rbac_agent.policy import Principal

STATIC_DIR = Path(__file__).parent / "static"
log = logging.getLogger("rbac_agent")


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=1, max_length=200)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class ChatRequest(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=30)


def _principal_out(p: Principal) -> dict[str, Any]:
    return {
        "email": p.email,
        "name": p.name,
        "role": p.role,
        "tenant": p.tenant,
        "permissions": sorted(p.permissions),
    }


def _build_llm_client(settings: Settings) -> Any:
    from openai import OpenAI

    return OpenAI(
        api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else None,
        base_url=settings.llm_base_url,
    )


def _llm_error_detail(exc: openai.APIError) -> str:
    """A short, actionable message for the UI. The provider's full error goes to the log."""
    if isinstance(exc, openai.AuthenticationError):
        return "The LLM provider rejected the API key. Check LLM_API_KEY in .env."
    if isinstance(exc, openai.RateLimitError):
        return "The LLM provider is rate limiting this key or the account has no credit left."
    if isinstance(exc, openai.NotFoundError):
        return "The LLM provider does not recognise the model. Check LLM_MODEL in .env."
    if isinstance(exc, openai.APIConnectionError):
        return "Could not reach the LLM provider. Check LLM_BASE_URL and your network."
    return "The LLM provider returned an error. See the agent logs for details."


def create_app(
    settings: Settings | None = None,
    auth: PocketBaseAuth | None = None,
    llm_client: Any | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with db.session(settings.database_path) as conn:
            db.init_db(conn, seed=settings.seed_on_startup)
        client = llm_client
        if client is None and settings.llm_configured:
            client = _build_llm_client(settings)
        if client is None:
            log.warning("LLM_API_KEY is not set: login works, but /api/chat will return 503.")
        app.state.agent = (
            Agent(
                client=client,
                model=settings.llm_model,
                connection_factory=lambda: db.connect(settings.database_path),
                max_tool_rounds=settings.llm_max_tool_rounds,
            )
            if client
            else None
        )
        yield

    app = FastAPI(title="RBAC Agent Demo", version="0.1.0", lifespan=lifespan)
    app.state.auth = auth or PocketBaseAuth(
        settings.pocketbase_url, timeout=settings.pocketbase_timeout_s
    )

    def current_principal(
        request: Request, authorization: Annotated[str | None, Header()] = None
    ) -> Principal:
        token = (authorization or "").removeprefix("Bearer ").strip()
        try:
            return request.app.state.auth.verify(token)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except IdentityProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail="Identity provider unavailable.") from exc

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/healthz")
    def healthz() -> dict[str, Any]:
        return {"status": "ok", "llm_configured": app.state.agent is not None}

    @app.post("/api/login")
    def login(body: LoginRequest, request: Request) -> dict[str, Any]:
        try:
            token, principal = request.app.state.auth.login(body.email, body.password)
        except AuthError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except IdentityProviderUnavailable as exc:
            raise HTTPException(status_code=503, detail="Identity provider unavailable.") from exc
        return {"token": token, "user": _principal_out(principal)}

    @app.get("/api/me")
    def me(principal: Annotated[Principal, Depends(current_principal)]) -> dict[str, Any]:
        return _principal_out(principal)

    @app.post("/api/chat")
    def chat(
        body: ChatRequest,
        request: Request,
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> dict[str, Any]:
        agent: Agent | None = request.app.state.agent
        if agent is None:
            raise HTTPException(
                status_code=503, detail="LLM is not configured. Set LLM_API_KEY in .env."
            )
        try:
            result = agent.run(principal, [m.model_dump() for m in body.messages])
        except openai.APIError as exc:
            log.error("LLM request failed: %s", exc)
            raise HTTPException(status_code=502, detail=_llm_error_detail(exc)) from exc
        return {"answer": result.answer, "tool_calls": [asdict(t) for t in result.tool_calls]}

    return app


def run() -> None:
    import uvicorn

    settings = get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(), format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    run()

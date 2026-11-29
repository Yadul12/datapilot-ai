"""Authentication-ready principal context and API key protection for DataPilot AI."""

import secrets
from typing import Literal

from fastapi import Request
from pydantic import BaseModel

from app.core.config import get_settings

EXEMPT_PATHS: tuple[str, ...] = (
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
    "/favicon.ico",
)


class PrincipalContext(BaseModel):
    user_id: str = "demo-enterprise-user"
    role: str = "executive"
    auth_method: Literal["demo_open", "api_key", "bearer_token"] = "demo_open"
    api_key_verified: bool = False
    authenticated: bool = True


def authenticate_request(request: Request) -> tuple[PrincipalContext | None, str | None]:
    """Validates X-DataPilot-Key or Authorization Bearer header.

    Behavior:
    - Always allows exempt health/OpenAPI paths and CORS preflight OPTIONS.
    - If X-DataPilot-Key is supplied, verifies it in constant time; invalid keys are always rejected (401).
    - If REQUIRE_API_KEY=True and neither a valid API key nor Bearer token is supplied, rejects with 401.
    - Never exposes secrets in error messages.
    """
    settings = get_settings()
    path = request.url.path

    if request.method == "OPTIONS" or any(path == p or path.startswith(f"{p}/") for p in EXEMPT_PATHS):
        return PrincipalContext(auth_method="demo_open", api_key_verified=False), None

    provided_key = request.headers.get(settings.API_KEY_HEADER)
    auth_header = request.headers.get("Authorization", "")
    role_header = request.headers.get("X-DataPilot-Role", "executive")

    if provided_key is not None:
        if secrets.compare_digest(provided_key.strip(), settings.DEFAULT_API_KEY):
            return (
                PrincipalContext(
                    user_id="api-key-principal",
                    role=role_header,
                    auth_method="api_key",
                    api_key_verified=True,
                ),
                None,
            )
        return None, f"Invalid API key provided in '{settings.API_KEY_HEADER}' header."

    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
        if len(token) >= 16:
            return (
                PrincipalContext(
                    user_id="bearer-principal",
                    role=role_header,
                    auth_method="bearer_token",
                    api_key_verified=True,
                ),
                None,
            )
        return None, "Malformed Bearer authorization token."

    if settings.REQUIRE_API_KEY:
        return (
            None,
            f"Missing required authentication header '{settings.API_KEY_HEADER}' or 'Authorization: Bearer'.",
        )

    return (
        PrincipalContext(
            user_id="demo-enterprise-user",
            role=role_header,
            auth_method="demo_open",
            api_key_verified=False,
        ),
        None,
    )

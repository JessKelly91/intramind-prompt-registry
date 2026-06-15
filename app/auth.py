"""API-key authentication for the Prompt Registry service."""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException

from app.config import get_settings

_DEV_ADMIN_KEY = "admin-dev-key"
_DEV_SERVICE_KEY = "service-dev-key"


class AuthError(HTTPException):
    """401 raised when an API key is missing or invalid."""

    def __init__(self, detail: str = "Invalid or missing API key") -> None:
        super().__init__(status_code=401, detail=detail)


def _matches(value: str | None, known: str | None) -> bool:
    return bool(value and known and secrets.compare_digest(value, known))


def _admin_key_matches(api_key: str | None) -> bool:
    settings = get_settings()
    return _matches(api_key, settings.admin_api_key) or (
        settings.auth_dev_mode and _matches(api_key, _DEV_ADMIN_KEY)
    )


def _service_key_matches(api_key: str | None) -> bool:
    settings = get_settings()
    return _matches(api_key, settings.service_api_key) or (
        settings.auth_dev_mode and _matches(api_key, _DEV_SERVICE_KEY)
    )


async def require_reader(
    x_api_key: str = Header(..., alias="X-API-Key"),
) -> str:
    """Allow read access for either the service key or admin key."""

    if _service_key_matches(x_api_key) or _admin_key_matches(x_api_key):
        return x_api_key
    raise AuthError()


async def require_admin(
    x_api_key: str = Header(..., alias="X-API-Key"),
) -> str:
    """Allow write/admin access only for the admin key."""

    if _admin_key_matches(x_api_key):
        return x_api_key
    raise AuthError()

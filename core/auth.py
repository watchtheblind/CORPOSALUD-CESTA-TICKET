"""Auth mínima por token (Bearer)."""

import hmac
import os
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel


_bearer = HTTPBearer(auto_error=False)


class VerifiedUser(BaseModel):
    subject: str = "api-client"
    auth_disabled: bool = False


def _truthy(value: Optional[str]) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer),
) -> VerifiedUser:
    """Valida Bearer token contra API_AUTH_TOKEN. Reemplazable via dependency_overrides."""
    if _truthy(os.environ.get("API_AUTH_DISABLED")):
        return VerifiedUser(subject="anonymous", auth_disabled=True)

    expected = os.environ.get("API_AUTH_TOKEN", "")
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API auth no configurada",
            headers={"WWW-Authenticate": "Bearer"},
        )

    provided = credentials.credentials if credentials else ""
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return VerifiedUser(subject="api-client", auth_disabled=False)

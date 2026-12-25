"""Separate client and worker credentials; fail closed if unconfigured."""
import hmac
import os
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.core import config  # Load project .env before reading secrets.

bearer = HTTPBearer(auto_error=False)


def _require(credentials, env_name, label):
    key = os.getenv(env_name)
    if not key:
        raise HTTPException(503, f"{label} authentication not configured")
    if credentials is None or not hmac.compare_digest(
        credentials.credentials.encode("utf-8"), key.encode("utf-8")
    ):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})


def require_client_auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    _require(credentials, "CLIENT_API_KEY", "Agent")


def require_worker_auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    _require(credentials, "WORKER_API_KEY", "Worker")

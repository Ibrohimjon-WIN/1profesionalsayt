"""Admin authentication and session token utilities for ARGON AGENT."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import HTTPException, Request

from app.core.config import get_settings

TOKEN_TTL_SECONDS = 12 * 3600


def is_admin_auth_configured() -> bool:
    """Return True when an admin password is configured in environment."""
    pwd = get_settings().admin_password.strip()
    return bool(pwd and not pwd.startswith("CHANGE_ME"))


def _signing_key() -> bytes:
    s = get_settings()
    secret = s.admin_session_secret.strip()
    if not secret or secret.startswith("CHANGE_ME"):
        secret = f"{s.admin_username}:{s.admin_password}:{s.telegram_bot_token}"
    return hashlib.sha256(secret.encode("utf-8")).digest()


def verify_admin_credentials(username: str, password: str) -> bool:
    """Constant-time credential check against configured Admin credentials."""
    if not is_admin_auth_configured():
        return False
    s = get_settings()
    user_ok = hmac.compare_digest(username.strip(), s.admin_username.strip())
    pass_ok = hmac.compare_digest(password, s.admin_password)
    return user_ok and pass_ok


def create_admin_token(username: str) -> dict[str, Any]:
    """Issue a signed HMAC-SHA256 admin session token."""
    now = int(time.time())
    exp = now + TOKEN_TTL_SECONDS
    payload = {"sub": username, "role": "admin", "iat": now, "exp": exp}
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii").rstrip("=")
    sig = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return {"token": f"{payload_b64}.{sig}", "expires_at": exp, "username": username}


def verify_admin_token(token: str) -> dict[str, Any] | None:
    """Verify signed admin session token and expiration."""
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig = token.split(".", 1)
        expected_sig = hmac.new(_signing_key(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def extract_bearer_token(request: Request) -> str:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.query_params.get("token", "").strip()


def is_request_admin(request: Request) -> bool:
    """Check if the current HTTP request carries a valid Admin session token."""
    if not is_admin_auth_configured():
        # Local dev fallback only when no admin password is configured
        return True
    token = extract_bearer_token(request)
    return verify_admin_token(token) is not None


def require_admin(request: Request) -> dict[str, Any]:
    """Enforce Admin authentication on sensitive/admin endpoints."""
    if not is_admin_auth_configured():
        return {"sub": "local", "role": "admin"}
    token = extract_bearer_token(request)
    payload = verify_admin_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Admin authentication required")
    return payload

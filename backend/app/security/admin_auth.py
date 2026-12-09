"""HMAC-signed session authentication for the hidden ARGON AGENT Admin Panel."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict, deque

from app.core.config import get_settings

_EPHEMERAL_FALLBACK_SECRET = secrets.token_hex(32)
_LOGIN_ATTEMPTS: dict[str, deque[float]] = defaultdict(deque)


def _signing_secret() -> bytes:
    s = get_settings()
    raw = (s.admin_session_secret or "").strip()
    if raw and not raw.startswith("CHANGE_ME"):
        return raw.encode("utf-8")
    if s.admin_password and not s.admin_password.startswith("CHANGE_ME"):
        return hashlib.sha256(f"argon-admin:{s.admin_password}".encode("utf-8")).digest()
    return _EPHEMERAL_FALLBACK_SECRET.encode("utf-8")


def is_admin_configured() -> bool:
    s = get_settings()
    pw = (s.admin_password or "").strip()
    return bool(pw and not pw.startswith("CHANGE_ME") and not pw.startswith("YOUR_"))


def check_login_rate_limit(client_ip: str) -> bool:
    now = time.monotonic()
    bucket = _LOGIN_ATTEMPTS[client_ip or "local"]
    while bucket and now - bucket[0] > 60.0:
        bucket.popleft()
    if len(bucket) >= 10:
        return False
    bucket.append(now)
    return True


def verify_admin_credentials(username: str, password: str) -> bool:
    if not is_admin_configured():
        return False
    s = get_settings()
    user_ok = hmac.compare_digest(username.strip(), s.admin_username.strip())
    pass_ok = hmac.compare_digest(password, s.admin_password)
    return user_ok and pass_ok


def create_admin_token(username: str, ttl_seconds: int = 8 * 3600) -> str:
    payload = {
        "sub": username,
        "role": "admin",
        "exp": int(time.time()) + ttl_seconds,
    }
    payload_b64 = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")
    sig = hmac.new(_signing_secret(), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_admin_token(token: str) -> dict | None:
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig = token.split(".", 1)
        expected_sig = hmac.new(
            _signing_secret(), payload_b64.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None

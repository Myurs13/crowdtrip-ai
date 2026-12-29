"""Security utilities: Argon2id password hashing, signed tokens, rate limiting, validation."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from collections import defaultdict, deque
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from . import config

_ph = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2)

# Simple sliding-window in-memory rate limiter
_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9\s\-()]{8,18}$")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    if not password_hash or not password:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError, Exception):
        return False


def validate_password_strength(password: str) -> str | None:
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password):
        return "Password must contain at least one letter."
    if not re.search(r"\d", password):
        return "Password must contain at least one number."
    return None


def validate_email(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip()))


def validate_phone(phone: str) -> bool:
    if not phone:
        return True
    return bool(PHONE_RE.match(phone.strip()))


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def create_session_token(user_id: str, ttl_seconds: int = config.SESSION_TTL_SECONDS) -> str:
    payload = {
        "uid": user_id,
        "iat": int(time.time()),
        "exp": int(time.time()) + ttl_seconds,
    }
    body = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(config.SESSION_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64url_encode(sig)}"


def verify_session_token(token: str | None) -> str | None:
    if not token or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) != 2:
        return None
    body, sig_b64 = parts
    expected = hmac.new(config.SESSION_SECRET.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    try:
        actual = _b64url_decode(sig_b64)
    except Exception:
        return None
    if not hmac.compare_digest(expected, actual):
        return None
    try:
        payload = json.loads(_b64url_decode(body).decode("utf-8"))
    except Exception:
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    uid = payload.get("uid")
    return str(uid) if uid else None


def check_rate_limit(key: str, max_requests: int = 30, window_seconds: int = 60) -> bool:
    """Return True if request is allowed, False if rate limit exceeded."""
    now = time.monotonic()
    q = _RATE_BUCKETS[key]
    cutoff = now - window_seconds
    while q and q[0] < cutoff:
        q.popleft()
    if len(q) >= max_requests:
        return False
    q.append(now)
    return True


def sanitize_text(value: Any, max_len: int = 1000) -> str:
    if value is None:
        return ""
    s = str(value).strip()
    return s[:max_len]


def mask_user_public(row: dict[str, Any]) -> dict[str, Any]:
    """Return safe public traveller profile — never expose password_hash, email, or phone."""
    interests = row.get("travel_interests")
    if isinstance(interests, str):
        try:
            interests = json.loads(interests)
        except Exception:
            interests = []
    return {
        "id": row["id"],
        "full_name": row["full_name"],
        "avatar_url": row.get("avatar_url") or "",
        "bio": row.get("bio") or "",
        "home_city": row.get("home_city") or "Bengaluru",
        "travel_interests": interests or [],
        "verification_status": row.get("verification_status") or "email_pending",
        "phone_verified": bool(row.get("phone_verified")),
        "email_verified": bool(row.get("email_verified")),
        "is_demo": bool(row.get("is_demo")),
        "created_at": row.get("created_at"),
    }


def mask_user_private(row: dict[str, Any]) -> dict[str, Any]:
    """Return full authenticated user's own profile (still omitting password_hash)."""
    pub = mask_user_public(row)
    pub.update({
        "email": row["email"],
        "phone": row.get("phone") or "",
        "onboarding_completed": bool(row.get("onboarding_completed")),
    })
    return pub

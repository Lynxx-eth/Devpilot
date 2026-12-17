"""Single-owner authentication: Argon2 password, optional TOTP, signed httpOnly session cookie."""
from __future__ import annotations

import time
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import OwnerProfile, now

COOKIE = "devpilot_session"
_hasher = PasswordHasher()
_failures: dict[str, list[float]] = {}


def hash_password(pw: str) -> str:
    return _hasher.hash(pw)


def verify_password(hashed: str, pw: str) -> bool:
    if not hashed:
        return False
    try:
        return _hasher.verify(hashed, pw)
    except VerifyMismatchError:
        return False
    except Exception:  # noqa: BLE001  malformed hash
        return False


def check_lockout(ip: str) -> None:
    recent = [t for t in _failures.get(ip, []) if time.time() - t < 300]
    _failures[ip] = recent
    if len(recent) >= 5:
        raise HTTPException(429, "Too many failed attempts. Wait 5 minutes and try again")


def record_failure(ip: str) -> None:
    _failures.setdefault(ip, []).append(time.time())


def clear_failures(ip: str) -> None:
    _failures.pop(ip, None)


def make_token() -> str:
    s = get_settings()
    exp = now() + timedelta(hours=s.session_hours)
    return jwt.encode({"sub": "owner", "exp": exp}, s.secret_key, algorithm="HS256")


def require_owner(request: Request, db: Session = Depends(get_db)) -> OwnerProfile:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue")
    try:
        jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise HTTPException(401, "Your session expired. Sign in again") from e
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-devpilot") != "1":
        # Simple CSRF guard: browsers can't add custom headers to cross-site form posts.
        raise HTTPException(403, "Missing request header")
    owner = db.query(OwnerProfile).first()
    if owner is None:
        raise HTTPException(401, "Set up your account first")
    return owner

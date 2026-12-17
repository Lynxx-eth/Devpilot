"""Encrypt secrets at rest (API keys, OAuth tokens, TOTP secret) with a key derived from DEVPILOT_SECRET_KEY."""
import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from ..config import get_settings


def _fernet() -> Fernet:
    raw = hashlib.sha256(("devpilot-at-rest:" + get_settings().secret_key).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(raw))


def encrypt(plain: str) -> str:
    if not plain:
        return ""
    return _fernet().encrypt(plain.encode()).decode()


def decrypt(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken:
        return ""

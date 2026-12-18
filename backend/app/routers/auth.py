import hmac

import pyotp
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import OwnerProfile
from ..security import (COOKIE, check_lockout, clear_failures, hash_password, make_token, record_failure,
                        require_owner, verify_password)
from ..services import audit
from ..services.crypto import decrypt, encrypt

router = APIRouter(prefix="/api/auth", tags=["auth"])


class SetupIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(default="", max_length=200)
    password: str = Field(min_length=10, max_length=200)
    setup_code: str = Field(default="", max_length=200)


class LoginIn(BaseModel):
    password: str
    code: str = ""


def _set_cookie(resp: Response) -> None:
    s = get_settings()
    resp.set_cookie(COOKIE, make_token(), httponly=True, samesite="lax", secure=s.cookie_secure,
                    max_age=s.session_hours * 3600, path="/")


@router.get("/status")
def status(request: Request, db: Session = Depends(get_db)):
    owner = db.query(OwnerProfile).first()
    signed_in = False
    if owner and request.cookies.get(COOKIE):
        try:
            import jwt
            jwt.decode(request.cookies[COOKIE], get_settings().secret_key, algorithms=["HS256"])
            signed_in = True
        except Exception:  # noqa: BLE001
            signed_in = False
    return {"needs_setup": owner is None, "setup_code_required": owner is None and bool(get_settings().setup_code),
            "signed_in": signed_in, "totp": bool(owner and owner.totp_enabled),
            "reset_available": len(_reset_code()) >= 8,
            "name": owner.name if owner and signed_in else ""}


@router.post("/setup")
def setup(data: SetupIn, resp: Response, db: Session = Depends(get_db)):
    if db.query(OwnerProfile).first():
        raise HTTPException(409, "DevPilot is already set up. Sign in instead")
    expected = get_settings().setup_code
    if expected and not hmac.compare_digest(data.setup_code.strip().encode(), expected.encode()):
        raise HTTPException(403, "That setup code is wrong. It's the DEVPILOT_SETUP_CODE value on your server")
    db.add(OwnerProfile(name=data.name.strip(), email=data.email.strip(), password_hash=hash_password(data.password)))
    audit.log(db, "owner", "account.created")
    db.commit()
    _set_cookie(resp)
    return {"ok": True}


@router.post("/login")
def login(data: LoginIn, request: Request, resp: Response, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    check_lockout(ip)
    owner = db.query(OwnerProfile).first()
    if owner is None:
        raise HTTPException(400, "Set up your account first")
    if not verify_password(owner.password_hash, data.password):
        record_failure(ip)
        raise HTTPException(401, "That password isn't right")
    if owner.totp_enabled:
        if not data.code:
            raise HTTPException(401, "Enter the 6-digit code from your authenticator app")
        if not pyotp.TOTP(decrypt(owner.totp_secret)).verify(data.code.strip(), valid_window=1):
            record_failure(ip)
            raise HTTPException(401, "That code isn't right or has expired")
    clear_failures(ip)
    audit.log(db, "owner", "signed_in")
    db.commit()
    _set_cookie(resp)
    return {"ok": True}


@router.post("/logout")
def logout(resp: Response):
    resp.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=10, max_length=200)


@router.post("/password")
def change_password(data: PasswordIn, owner: OwnerProfile = Depends(require_owner), db: Session = Depends(get_db)):
    if not verify_password(owner.password_hash, data.current):
        raise HTTPException(400, "Your current password isn't right")
    owner.password_hash = hash_password(data.new)
    audit.log(db, "owner", "password.changed")
    db.commit()
    return {"ok": True}


class ResetIn(BaseModel):
    reset_code: str = Field(max_length=200)
    new: str = Field(min_length=10, max_length=200)
    code: str = ""


def _reset_code() -> str:
    s = get_settings()
    return (s.reset_code or s.setup_code or "").strip()


@router.post("/reset-password")
def reset_password(data: ResetIn, request: Request, db: Session = Depends(get_db)):
    # Forgotten password: proven by a code only the server owner can read (an env var in the hosting dashboard).
    ip = request.client.host if request.client else "?"
    check_lockout(ip)
    owner = db.query(OwnerProfile).first()
    if owner is None:
        raise HTTPException(400, "Set up your account first")
    expected = _reset_code()
    if len(expected) < 8:
        raise HTTPException(400, "Password reset is off. In your Render dashboard, open the DevPilot service > "
                                 "Environment, add DEVPILOT_RESET_CODE with a long random value, save, wait for the "
                                 "redeploy, then try again")
    if not hmac.compare_digest(data.reset_code.strip().encode(), expected.encode()):
        record_failure(ip)
        raise HTTPException(403, "That reset code is wrong. It's the DEVPILOT_SETUP_CODE (or DEVPILOT_RESET_CODE) "
                                 "value in your Render dashboard > Environment")
    if owner.totp_enabled and not pyotp.TOTP(decrypt(owner.totp_secret)).verify(data.code.strip(), valid_window=1):
        record_failure(ip)
        raise HTTPException(401, "Enter the 6-digit code from your authenticator app")
    owner.password_hash = hash_password(data.new)
    clear_failures(ip)
    audit.log(db, "owner", "password.reset")
    db.commit()
    return {"ok": True}


@router.post("/totp/start")
def totp_start(owner: OwnerProfile = Depends(require_owner), db: Session = Depends(get_db)):
    secret = pyotp.random_base32()
    owner.totp_secret = encrypt(secret)
    owner.totp_enabled = False
    db.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=owner.email or owner.name or "owner", issuer_name="DevPilot")
    return {"secret": secret, "uri": uri}


class CodeIn(BaseModel):
    code: str


@router.post("/totp/enable")
def totp_enable(data: CodeIn, owner: OwnerProfile = Depends(require_owner), db: Session = Depends(get_db)):
    secret = decrypt(owner.totp_secret)
    if not secret or not pyotp.TOTP(secret).verify(data.code.strip(), valid_window=1):
        raise HTTPException(400, "That code didn't match. Check your phone's clock and try again")
    owner.totp_enabled = True
    audit.log(db, "owner", "totp.enabled")
    db.commit()
    return {"ok": True}


@router.post("/totp/disable")
def totp_disable(data: CodeIn, owner: OwnerProfile = Depends(require_owner), db: Session = Depends(get_db)):
    if owner.totp_enabled and not pyotp.TOTP(decrypt(owner.totp_secret)).verify(data.code.strip(), valid_window=1):
        raise HTTPException(400, "That code isn't right")
    owner.totp_enabled = False
    owner.totp_secret = ""
    audit.log(db, "owner", "totp.disabled")
    db.commit()
    return {"ok": True}

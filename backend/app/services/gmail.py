"""Gmail over plain REST + OAuth 2.0 (no password is ever stored).

Setup (one time, in Google Cloud Console):
  1. Create a project, enable the Gmail API.
  2. OAuth consent screen: External, add your Gmail as a test user, then set Publishing status to
     "In production". In "Testing" mode Google expires refresh tokens after 7 days and sync silently stops.
     You will see an "unverified app" warning when you connect; that's expected for a personal app.
  3. Credentials: OAuth client ID, type "Web application",
     redirect URI = {backend_public_url}/api/gmail/callback
  4. Paste the client ID and secret into DevPilot Settings and click Connect Gmail.
"""
from __future__ import annotations

import base64
import secrets
import time
from email.message import EmailMessage
from email.utils import make_msgid, parseaddr
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from . import settings_store as ss

SCOPES = "https://www.googleapis.com/auth/gmail.modify openid email"
API = "https://gmail.googleapis.com/gmail/v1/users/me"
_token_cache: dict[str, tuple[str, float]] = {}
_pending_states: dict[str, float] = {}


class GmailError(Exception):
    pass


def redirect_uri() -> str:
    return get_settings().backend_public_url.rstrip("/") + "/api/gmail/callback"


def connected(db: Session) -> bool:
    return bool(ss.get(db, "gmail.refresh_token"))


def auth_url(db: Session) -> str:
    client_id = ss.get(db, "gmail.client_id")
    if not client_id or not ss.get(db, "gmail.client_secret"):
        raise GmailError("Save your Google OAuth client ID and secret first")
    state = secrets.token_urlsafe(24)
    _pending_states[state] = time.time()
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri(), "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state, "include_granted_scopes": "true",
    })


def finish_auth(db: Session, code: str, state: str) -> str:
    started = _pending_states.pop(state, None)
    if not started or time.time() - started > 900:
        raise GmailError("This sign-in link expired. Start again from Settings")
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": ss.get(db, "gmail.client_id"), "client_secret": ss.get(db, "gmail.client_secret"),
        "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=20)
    if r.status_code >= 400:
        raise GmailError(f"Google refused the sign-in: {r.text[:200]}")
    data = r.json()
    if not data.get("refresh_token"):
        raise GmailError("Google did not return a refresh token. Remove DevPilot's access in your Google account and connect again")
    ss.put(db, "gmail.refresh_token", data["refresh_token"])
    _token_cache["t"] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)) - 60)
    profile = _get(db, "/profile")
    ss.put(db, "gmail.address", profile.get("emailAddress", ""))
    db.commit()
    return profile.get("emailAddress", "")


def disconnect(db: Session) -> None:
    ss.put(db, "gmail.refresh_token", "")
    ss.put(db, "gmail.address", "")
    _token_cache.clear()


def _access_token(db: Session) -> str:
    tok = _token_cache.get("t")
    if tok and tok[1] > time.time():
        return tok[0]
    refresh = ss.get(db, "gmail.refresh_token")
    if not refresh:
        raise GmailError("Gmail is not connected")
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "client_id": ss.get(db, "gmail.client_id"), "client_secret": ss.get(db, "gmail.client_secret"),
        "refresh_token": refresh, "grant_type": "refresh_token"}, timeout=20)
    if r.status_code >= 400:
        raise GmailError("Gmail access expired or was revoked. Reconnect Gmail in Settings")
    data = r.json()
    _token_cache["t"] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)) - 60)
    return data["access_token"]


def _get(db: Session, path: str, params: dict | None = None) -> dict:
    r = httpx.get(API + path, params=params, headers={"Authorization": f"Bearer {_access_token(db)}"}, timeout=30)
    if r.status_code >= 400:
        raise GmailError(f"Gmail error {r.status_code}: {r.text[:200]}")
    return r.json()


def send(db: Session, *, to: str, subject: str, body: str, thread_id: str = "", in_reply_to: str = "") -> dict:
    sender = ss.get(db, "gmail.address")
    msg = EmailMessage()
    msg["To"] = to
    if sender:
        msg["From"] = sender
    msg["Subject"] = subject
    msg_id = make_msgid(domain=(sender.split("@")[-1] if sender else "devpilot.local"))
    msg["Message-ID"] = msg_id
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body)
    payload: dict = {"raw": base64.urlsafe_b64encode(msg.as_bytes()).decode()}
    if thread_id:
        payload["threadId"] = thread_id
    r = httpx.post(API + "/messages/send", json=payload,
                   headers={"Authorization": f"Bearer {_access_token(db)}"}, timeout=30)
    if r.status_code >= 400:
        raise GmailError(f"Gmail could not send: {r.text[:200]}")
    data = r.json()
    return {"id": data.get("id", ""), "thread_id": data.get("threadId", ""), "rfc_id": msg_id}


def _decode_body(payload: dict) -> str:
    if payload.get("mimeType", "").startswith("text/plain") and payload.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(payload["body"]["data"] + "==").decode("utf-8", errors="replace")
    for part in payload.get("parts", []) or []:
        text = _decode_body(part)
        if text:
            return text
    return ""


def _has_attachments(payload: dict) -> bool:
    for part in payload.get("parts", []) or []:
        if part.get("filename") or _has_attachments(part):
            return True
    return False


def strip_quoted(text: str) -> str:
    """Drop the quoted history under a reply ("On ... wrote:" / lines starting with >)."""
    out = []
    for line in text.splitlines():
        if line.startswith(">") or (line.startswith("On ") and line.rstrip().endswith("wrote:")):
            break
        out.append(line)
    return "\n".join(out).strip()


def fetch_new_inbound(db: Session, thread_ids: list[str]) -> list[dict]:
    """Return new inbound messages in threads DevPilot started. Only those threads are read."""
    me = (ss.get(db, "gmail.address") or "").lower()
    results = []
    for tid in thread_ids:
        thread = _get(db, f"/threads/{tid}", {"format": "full"})
        for m in thread.get("messages", []):
            headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
            sender = parseaddr(headers.get("from", ""))[1].lower()
            if not sender or sender == me:
                continue
            results.append({
                "gmail_id": m["id"], "thread_id": tid, "from": sender, "subject": headers.get("subject", ""),
                "rfc_id": headers.get("message-id", ""), "body": strip_quoted(_decode_body(m.get("payload", {}))),
                "has_attachments": _has_attachments(m.get("payload", {})),
            })
    return results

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
import hashlib
import hmac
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
_used_states: dict[str, float] = {}


class GmailError(Exception):
    pass


def redirect_uri() -> str:
    return get_settings().backend_public_url.rstrip("/") + "/api/gmail/callback"


def connected(db: Session) -> bool:
    return bool(ss.get(db, "gmail.refresh_token")) or _bridge_ready(db)


# ------------------------------------------------------------------ Apps Script bridge
# The easy way to connect: the owner pastes a tiny script into script.google.com and deploys it as a web app.
# DevPilot asks it (with a private key) for a short-lived Gmail access token, then uses the normal Gmail API.
# No Google Cloud project, client ID or secret is needed, and it works on hosts that block SMTP ports.

SCRIPT_URL_PREFIX = "https://script.google.com/macros/s/"

SCRIPT_TEMPLATE = """// DevPilot mail bridge: lets your DevPilot send from your Gmail and read replies to its emails.
// Keep this key private. Anyone with it AND your web app link could use your Gmail.
const DEVPILOT_KEY = "__KEY__";

function doPost(e) {
  var req = {};
  try { req = JSON.parse(e.postData.contents); } catch (err) {}
  if (req.key !== DEVPILOT_KEY) return answer({ error: "wrong key" });
  if (req.action === "token") {
    return answer({ token: ScriptApp.getOAuthToken(), email: Session.getEffectiveUser().getEmail() });
  }
  return answer({ error: "unknown action" });
}

function answer(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

// Click Run on this once so Google asks you for Gmail permission.
function authorize() {
  GmailApp.getInboxUnreadCount();
}
"""


def _bridge(db: Session) -> tuple[str, str]:
    return (str(ss.get(db, "gmail.script_url") or "").strip(), str(ss.get(db, "gmail.script_key") or "").strip())


def _bridge_ready(db: Session) -> bool:
    url, key = _bridge(db)
    return bool(url and key)


def script_source(db: Session) -> str:
    key = str(ss.get(db, "gmail.script_key") or "")
    if not key:
        key = secrets.token_urlsafe(32)
        ss.put(db, "gmail.script_key", key)
        db.commit()
    return SCRIPT_TEMPLATE.replace("__KEY__", key)


def _bridge_token(db: Session, url: str = "", key: str = "") -> dict:
    if not url:
        url, key = _bridge(db)
    try:
        # Apps Script answers a POST with a redirect to the result, which must be fetched with GET.
        r = httpx.post(url, json={"key": key, "action": "token"}, follow_redirects=True, timeout=30)
    except httpx.HTTPError as e:
        raise GmailError(f"Couldn't reach your Apps Script: {e}") from e
    try:
        data = r.json()
    except ValueError:
        text = r.text.lower()
        if "sign in" in text or "accounts.google.com" in text or r.status_code in (401, 403):
            raise GmailError("Your Apps Script isn't public. In Deploy > Manage deployments, set Who has access "
                             "to Anyone, then copy the new link") from None
        raise GmailError("That link didn't answer like the DevPilot script. Check you copied the Web app URL "
                         "ending in /exec, and that you pasted the whole script") from None
    if data.get("error") == "wrong key":
        raise GmailError("The script's key doesn't match. Copy the script from DevPilot again, replace all the "
                         "code in Apps Script, then Deploy > Manage deployments > edit > New version")
    if not data.get("token"):
        raise GmailError(f"Your Apps Script answered with an error: {str(data.get('error') or data)[:200]}. If it "
                         "mentions permission, click Run on the authorize function in the script editor first")
    return data


def connect_script(db: Session, url: str) -> str:
    url = "".join((url or "").split())
    if not url.startswith(SCRIPT_URL_PREFIX) or not url.rstrip("/").endswith("/exec"):
        raise GmailError("Paste the Web app URL from Apps Script. It starts with "
                         "https://script.google.com/macros/s/ and ends with /exec")
    key = str(ss.get(db, "gmail.script_key") or "")
    if not key:
        raise GmailError("Copy the script from DevPilot first, so it has your private key")
    data = _bridge_token(db, url, key)
    _token_cache["t"] = (data["token"], time.time() + 45 * 60)
    try:
        profile = _get(db, "/profile")
    except GmailError as e:
        _token_cache.clear()
        if "has not been used" in str(e) or "disabled" in str(e) or "403" in str(e):
            raise GmailError("Google needs the Gmail service turned on for your script. In the script editor, "
                             "click Services (+) on the left, choose Gmail API, click Add, then Deploy > Manage "
                             "deployments > edit > New version, and connect again") from e
        raise
    ss.put(db, "gmail.script_url", url)
    ss.put(db, "gmail.refresh_token", "")
    ss.put(db, "gmail.address", profile.get("emailAddress", "") or data.get("email", ""))
    db.commit()
    return ss.get(db, "gmail.address")


def _client(db: Session) -> tuple[str, str]:
    # Copy-pasting from Google Cloud on a phone often adds spaces or line breaks, which Google rejects.
    return (str(ss.get(db, "gmail.client_id") or "").strip(), str(ss.get(db, "gmail.client_secret") or "").strip())


STATE_TTL = 1800


def _sign(payload: str) -> str:
    key = hashlib.sha256(("gmail-oauth:" + get_settings().secret_key).encode()).digest()
    return hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()[:32]


def make_state() -> str:
    # Signed rather than kept in memory, so a Render restart or redeploy mid sign-in doesn't break it.
    payload = f"{int(time.time())}.{secrets.token_urlsafe(12)}"
    return f"{payload}.{_sign(payload)}"


def check_state(state: str) -> bool:
    payload, _, sig = (state or "").rpartition(".")
    if not payload or not hmac.compare_digest(sig, _sign(payload)):
        return False
    try:
        issued = int(payload.split(".", 1)[0])
    except ValueError:
        return False
    if time.time() - issued > STATE_TTL or payload in _used_states:
        return False
    _used_states[payload] = time.time()
    for p, t in list(_used_states.items()):
        if time.time() - t > STATE_TTL:
            _used_states.pop(p, None)
    return True


# What Google's error codes mean, and what to do about each one.
GOOGLE_ERRORS = {
    "invalid_client": "Google says the client ID or client secret is wrong. In Google Cloud > Credentials, open your "
                      "OAuth client, copy the Client ID and Client secret again, paste them in Settings, save, then connect",
    "unauthorized_client": "Google says the client ID or client secret is wrong. In Google Cloud > Credentials, open "
                           "your OAuth client, copy both again, paste them in Settings, save, then connect",
    "redirect_uri_mismatch": "The redirect URI in Google Cloud doesn't match DevPilot. Copy the exact redirect URI "
                             "shown in Settings into your OAuth client's Authorized redirect URIs, save, wait a "
                             "minute, then connect",
    "invalid_grant": "Google's one-time sign-in code was already used or expired. Click Connect Gmail again and "
                     "finish within a few minutes",
    "access_denied": "Google reports the access was not granted. If your app is in Testing, add your Gmail as a test "
                     "user on the OAuth consent screen (or publish it to production), then connect and allow every "
                     "permission",
    "admin_policy_enforced": "Your Google Workspace admin blocks this app. Use a personal Gmail account",
    "org_internal": "The OAuth consent screen is set to Internal. Change the user type to External in Google Cloud",
}


def explain_google_error(code: str, description: str = "") -> str:
    raw = f"(Google said: {code or 'unknown error'}{', ' + description if description else ''})"
    msg = GOOGLE_ERRORS.get(code)
    return f"{msg}. {raw}" if msg else f"Google refused the sign-in {raw}"


def credentials_hint(db: Session) -> dict:
    # Enough to compare with Google Cloud (which shows secrets as ****abcd) without revealing the secret.
    client_id, client_secret = _client(db)
    return {"client_id": client_id, "secret_length": len(client_secret), "secret_end": client_secret[-4:],
            "secret_start": client_secret[:7]}


def check_credentials(db: Session) -> dict:
    """Ask Google whether the client ID and secret belong together, using a dummy sign-in code.

    Google checks the client first: a wrong pair answers invalid_client, a right pair answers invalid_grant
    (because the code is fake). Nothing is granted or stored.
    """
    client_id, client_secret = _client(db)
    hint = credentials_hint(db)
    if not client_id or not client_secret:
        return {"ok": False, "message": "Save your client ID and secret first", **hint}
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": "devpilot-credential-check", "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=20)
    try:
        err = r.json()
    except ValueError:
        err = {}
    code = str(err.get("error", r.status_code))
    if code == "invalid_grant":
        return {"ok": True, "message": "Google accepts this client ID and secret. Click Connect Gmail", **hint}
    if code in ("invalid_client", "unauthorized_client"):
        desc = str(err.get("error_description", ""))
        if "not found" in desc.lower() or "deleted" in desc.lower():
            msg = ("Google can't find an OAuth client with this ID. It may be deleted or from another project. "
                   "Copy the Client ID again from Google Cloud > Clients")
        else:
            msg = ("Google rejects this pair: the secret doesn't belong to this client ID. In Google Cloud > "
                   "Clients, open the client whose ID matches, compare the secret ending shown there with "
                   f"\"…{hint['secret_end']}\". If you can't see the full secret, click Add secret, copy the new "
                   "one, paste it here and save")
        return {"ok": False, "message": f"{msg}. (Google said: {code}{', ' + desc if desc else ''})", **hint}
    return {"ok": False, "message": explain_google_error(code, str(err.get("error_description", ""))[:150]), **hint}


def auth_url(db: Session) -> str:
    client_id, client_secret = _client(db)
    if not client_id or not client_secret:
        raise GmailError("Save your Google OAuth client ID and secret first")
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise GmailError("That doesn't look like a Google OAuth client ID. It should end in .apps.googleusercontent.com")
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect_uri(), "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": make_state(), "include_granted_scopes": "true",
    })


def finish_auth(db: Session, code: str, state: str) -> str:
    if not check_state(state):
        raise GmailError("This sign-in link expired. Click Connect Gmail again")
    client_id, client_secret = _client(db)
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "code": code, "client_id": client_id, "client_secret": client_secret,
        "redirect_uri": redirect_uri(), "grant_type": "authorization_code"}, timeout=20)
    if r.status_code >= 400:
        try:
            err = r.json()
        except ValueError:
            err = {}
        raise GmailError(explain_google_error(str(err.get("error", r.status_code)), str(err.get("error_description", ""))[:150]))
    data = r.json()
    if not data.get("refresh_token"):
        raise GmailError("Google did not return a refresh token. Remove DevPilot's access at myaccount.google.com/permissions and connect again")
    granted = set(str(data.get("scope", "")).split())
    if granted and "https://www.googleapis.com/auth/gmail.modify" not in granted:
        raise GmailError("You didn't tick the Gmail permission on Google's screen. Connect again and tick every box")
    ss.put(db, "gmail.refresh_token", data["refresh_token"])
    _token_cache["t"] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)) - 60)
    profile = _get(db, "/profile")
    ss.put(db, "gmail.address", profile.get("emailAddress", ""))
    db.commit()
    return profile.get("emailAddress", "")


def disconnect(db: Session) -> None:
    ss.put(db, "gmail.refresh_token", "")
    ss.put(db, "gmail.address", "")
    ss.put(db, "gmail.script_url", "")
    _token_cache.clear()


def _access_token(db: Session) -> str:
    tok = _token_cache.get("t")
    if tok and tok[1] > time.time():
        return tok[0]
    if _bridge_ready(db) and not ss.get(db, "gmail.refresh_token"):
        data = _bridge_token(db)
        _token_cache["t"] = (data["token"], time.time() + 45 * 60)
        return data["token"]
    refresh = ss.get(db, "gmail.refresh_token")
    if not refresh:
        raise GmailError("Gmail is not connected")
    client_id, client_secret = _client(db)
    r = httpx.post("https://oauth2.googleapis.com/token", data={
        "client_id": client_id, "client_secret": client_secret,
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

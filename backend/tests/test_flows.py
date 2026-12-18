"""End-to-end API tests mapped to the v1 acceptance criteria."""
import pyotp
import pytest

from app.services import ai, gmail, policy, research
from tests.conftest import PASSWORD


# 1. One owner can sign in securely -------------------------------------------------

def test_setup_only_once_and_login(client):
    assert client.post("/api/auth/setup", json={"name": "x", "password": "another-password"}).status_code == 409
    client.post("/api/auth/logout")
    client.cookies.clear()
    assert client.get("/api/dashboard").status_code == 401
    assert client.post("/api/auth/login", json={"password": "wrong-password"}).status_code == 401
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
    assert client.get("/api/dashboard").status_code == 200


def test_lockout_after_failures(client):
    client.cookies.clear()
    for _ in range(5):
        client.post("/api/auth/login", json={"password": "nope-nope-nope"})
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 429


def test_csrf_header_required(client):
    r = client.post("/api/leads", json={"company": "A"}, headers={"x-devpilot": ""})
    assert r.status_code == 403


def test_totp(client):
    secret = client.post("/api/auth/totp/start").json()["secret"]
    assert client.post("/api/auth/totp/enable", json={"code": "000000"}).status_code == 400
    assert client.post("/api/auth/totp/enable", json={"code": pyotp.TOTP(secret).now()}).status_code == 200
    client.cookies.clear()
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 401
    r = client.post("/api/auth/login", json={"password": PASSWORD, "code": pyotp.TOTP(secret).now()})
    assert r.status_code == 200


# 2. Owner can edit services, rates, availability and portfolio ------------------------

def test_profile_services_portfolio(client):
    p = client.get("/api/profile").json()
    p.update(headline="Full-stack developer", skills=["Next.js", "FastAPI"], hourly_rate=80)
    assert client.put("/api/profile", json=p).json()["hourly_rate"] == 80
    s = client.post("/api/services", json={"name": "Web app", "price_from": 3000, "price_to": 9000}).json()
    assert client.get("/api/services").json()[0]["id"] == s["id"]
    e = client.post("/api/portfolio", json={"title": "Clinic booking", "industry": "Healthcare", "verified": True,
                                           "url": "https://example.com/clinic"}).json()
    assert e["verified"] is True


# 3. Leads can be added, researched, scored and deduplicated ----------------------------

HTML = """<html><head><title>Acme Bakery</title></head><body>
<p>© 2019 Acme Bakery</p><a href="mailto:hello@acme-bakery.test">Email</a><img src=a.png><p>Fresh bread</p></body></html>"""


def test_lead_dedupe_and_research(client, monkeypatch):
    a = client.post("/api/leads", json={"company": "Acme", "website": "acme-bakery.test", "industry": "Food"}).json()
    assert client.post("/api/leads", json={"company": "Acme 2", "website": "https://www.acme-bakery.test/"}).status_code == 409
    monkeypatch.setattr(research, "fetch", lambda url: ("https://acme-bakery.test/", HTML, 2000, 0.4, True))
    lead = client.post(f"/api/leads/{a['id']}/research").json()
    assert lead["email"] == "hello@acme-bakery.test"
    assert lead["analysis"]["signals"]["mobile_viewport"] is False
    assert any("mobile" in o for o in lead["analysis"]["opportunities"])
    assert lead["score"] >= 50 and lead["status"] == "qualified"
    assert all("reason" in r for r in lead["score_reasons"])


def test_csv_import_skips_duplicates(client):
    csv_text = "Company,Email,Website\nNorthstar,hi@northstar.test,northstar.test\nDup,hi@northstar.test,\n,,\n"
    r = client.post("/api/leads/import", files={"file": ("leads.csv", csv_text, "text/csv")}).json()
    assert r["added"] == 1 and r["skipped_count"] == 1 and len(r["errors"]) == 1


def test_private_address_blocked():
    with pytest.raises(research.FetchError):
        research.fetch("http://127.0.0.1:8000/")


# 4. Initial outreach drafts require owner approval -----------------------------------

def _lead(client, **kw):
    data = {"company": "Mira Home", "contact_name": "Mira Lee", "email": "mira@mira.test", "website": "mira.test"}
    data.update(kw)
    return client.post("/api/leads", json=data).json()


def test_outreach_needs_approval_and_respects_optout(client, monkeypatch):
    lead = _lead(client)
    msg = client.post(f"/api/leads/{lead['id']}/draft").json()
    assert msg["status"] == "needs_review"
    assert "unsubscribe" in msg["body"].lower()
    approvals = client.get("/api/approvals").json()
    assert approvals[0]["message"]["id"] == msg["id"]

    sent = []
    monkeypatch.setattr(gmail, "connected", lambda db: True)
    monkeypatch.setattr(gmail, "send", lambda db, **kw: sent.append(kw) or {"id": "g1", "thread_id": "t1", "rfc_id": "<a@b>"})
    r = client.post(f"/api/messages/{msg['id']}/approve", json={}).json()
    assert r["status"] == "sent" and len(sent) == 1
    assert client.get(f"/api/leads/{lead['id']}").json()["status"] == "contacted"

    # Opted-out contacts can never be drafted again.
    client.patch(f"/api/leads/{lead['id']}", json={"status": "opted_out"})
    assert client.post(f"/api/leads/{lead['id']}/draft").status_code in (400, 409)


def test_without_gmail_message_waits_for_manual_send(client):
    lead = _lead(client)
    msg = client.post(f"/api/leads/{lead['id']}/draft").json()
    r = client.post(f"/api/messages/{msg['id']}/approve", json={"body": "Edited body"}).json()
    assert r["status"] == "approved" and "Gmail" in r["error"]
    assert client.post(f"/api/messages/{msg['id']}/mark-sent").json()["status"] == "sent"


# 5. Replies keep thread context; routine boundaries are enforced ----------------------

def _sent_conversation(client, monkeypatch):
    lead = _lead(client)
    msg = client.post(f"/api/leads/{lead['id']}/draft").json()
    monkeypatch.setattr(gmail, "connected", lambda db: True)
    monkeypatch.setattr(gmail, "send", lambda db, **kw: {"id": "g", "thread_id": "t", "rfc_id": "<x@y>"})
    client.post(f"/api/messages/{msg['id']}/approve", json={})
    return client.get("/api/conversations").json()[0]["id"]


def test_pricing_question_always_escalates(client, monkeypatch):
    client.put("/api/settings", json={"replies.auto_send": True})
    cid = _sent_conversation(client, monkeypatch)
    conv = client.post(f"/api/conversations/{cid}/inbound", json={"body": "How much would this cost? Budget is $5k"}).json()
    assert conv["status"] == "needs_you"
    reply = [m for m in conv["messages"] if m["kind"] == "reply"][-1]
    assert reply["status"] == "needs_review" and reply["policy"]["allowed"] is False


def test_routine_reply_auto_sends_when_enabled(client, monkeypatch):
    client.put("/api/settings", json={"replies.auto_send": True, "replies.min_confidence": 0.7})
    cid = _sent_conversation(client, monkeypatch)
    conv = client.post(f"/api/conversations/{cid}/inbound", json={"body": "Thanks, got it. Will review."}).json()
    reply = [m for m in conv["messages"] if m["kind"] == "reply"][-1]
    assert reply["status"] == "sent" and reply["policy"]["auto_sent"] is True


def test_auto_send_off_escalates_everything(client, monkeypatch):
    cid = _sent_conversation(client, monkeypatch)
    conv = client.post(f"/api/conversations/{cid}/inbound", json={"body": "Thanks, got it."}).json()
    assert conv["status"] == "needs_you"


def test_unsubscribe_suppresses(client, monkeypatch):
    cid = _sent_conversation(client, monkeypatch)
    conv = client.post(f"/api/conversations/{cid}/inbound", json={"body": "Please remove me from your list. Unsubscribe."}).json()
    assert conv["status"] == "closed"
    assert conv["lead"]["status"] == "opted_out"


def test_policy_blocks_commitments_in_draft():
    v = policy.evaluate(inbound_text="Can we chat?", draft_text="Sure, I can deliver by Friday for $500.",
                        intent="schedule_call", confidence=0.99, auto_send=True,
                        allowed_intents=["schedule_call"], min_confidence=0.8, allowed_links=[])
    assert v["allowed"] is False


def test_policy_blocks_unknown_links():
    v = policy.evaluate(inbound_text="Can we chat?", draft_text="Book here: https://evil.example/x",
                        intent="schedule_call", confidence=0.99, auto_send=True,
                        allowed_intents=["schedule_call"], min_confidence=0.8, allowed_links=["https://cal.com/me"])
    assert v["allowed"] is False


# 6. Final quotes require owner approval; 7. approved projects get plans ---------------

def test_estimate_to_project(client):
    e = client.post("/api/estimates", json={"title": "Client portal", "brief":
                    "We need a client portal with login, file uploads and Stripe payments", "use_ai": True}).json()
    assert e["status"] == "draft"
    names = [i["name"] for i in e["items"]]
    assert "Payments integration" in names and "File uploads" in names
    tiers = e["breakdown"]["tiers"]
    assert tiers["competitive"]["price"] < tiers["recommended"]["price"] < tiers["premium"]["price"]
    assert any(a["kind"] == "quote" for a in client.get("/api/approvals").json())
    # Can't mark accepted before the owner approves a price.
    assert client.post(f"/api/estimates/{e['id']}/status", json={"status": "accepted"}).status_code == 400
    client.post(f"/api/estimates/{e['id']}/approve", json={"price": 6000, "weeks": 4})
    r = client.post(f"/api/estimates/{e['id']}/status", json={"status": "accepted"}).json()
    p = client.get(f"/api/projects/{r['project_id']}").json()
    phases = {t["phase"] for t in p["tasks"]}
    assert phases == {"requirements", "build", "quality"} and p["budget"] == 6000


# 8. Notifications are logged and recoverable ------------------------------------------

def test_notifications_logged(client, monkeypatch):
    cid = _sent_conversation(client, monkeypatch)
    client.post(f"/api/conversations/{cid}/inbound", json={"body": "What's your price?"})
    data = client.get("/api/notifications").json()
    assert data["unread"] >= 1
    assert client.post("/api/notifications/read-all").status_code == 200
    assert client.get("/api/notifications").json()["unread"] == 0


# AI provider switch ---------------------------------------------------------------------

def test_provider_switch_routes_calls(client, monkeypatch):
    calls = []
    monkeypatch.setattr(ai, "_call_openai", lambda *a: calls.append("openai") or ("ready", 10, 2))
    monkeypatch.setattr(ai, "_call_gemini", lambda *a: calls.append("gemini") or ("ready", 10, 2))
    client.put("/api/settings", json={"ai.openai_key": "sk-test", "ai.gemini_key": "g-test", "ai.provider": "openai"})
    s = client.get("/api/settings").json()["values"]
    assert s["ai.openai_key_set"] is True and "ai.openai_key" not in s
    assert client.post("/api/settings/ai/test", json={"provider": "openai"}).json()["ok"]
    client.put("/api/settings", json={"ai.provider": "gemini"})
    assert client.post("/api/settings/ai/test", json={"provider": "gemini"}).json()["ok"]
    assert calls == ["openai", "gemini"]
    assert client.get("/api/analytics").json()["ai_calls"] == 2


def test_budget_cap_stops_ai(client, monkeypatch):
    monkeypatch.setattr(ai, "_call_openai", lambda *a: ("ready", 10_000_000, 0))
    client.put("/api/settings", json={"ai.openai_key": "sk", "ai.provider": "openai", "ai.daily_budget": 0.5})
    client.post("/api/settings/ai/test", json={"provider": "openai"})
    r = client.post("/api/settings/ai/test", json={"provider": "openai"})
    assert r.status_code == 400 and "budget" in r.json()["detail"].lower()


def test_dashboard_zero_state(client):
    d = client.get("/api/dashboard").json()
    assert d["metrics"]["qualified_leads"] == 0 and d["metrics"]["revenue_month"] == 0
    assert len(d["activity"]) == 8 and not all(c["done"] for c in d["checklist"])


def test_backup(client):
    r = client.post("/api/backup").json()
    assert r["kb"] > 0
    assert any(b["file"] == r["file"] for b in client.get("/api/backups").json())


# Change requests: only the owner's approval changes budget and deadline -------------------

def _project(client):
    return client.post("/api/projects", json={"name": "Portal", "budget": 5000, "due_date": "2027-02-01"}).json()


def test_change_request_needs_owner_decision(client):
    p = _project(client)
    c = client.post(f"/api/projects/{p['id']}/changes",
                    json={"title": "Add Stripe payments", "description": "Checkout for subscriptions"}).json()
    assert c["status"] == "proposed" and c["hours"] > 0 and c["price"] > 0
    # Proposing a change alone does not touch the project.
    assert client.get(f"/api/projects/{p['id']}").json()["budget"] == 5000
    r = client.post(f"/api/changes/{c['id']}/decide", json={"decision": "approve", "price": 800, "extra_days": 5})
    assert r.json()["status"] == "approved"
    after = client.get(f"/api/projects/{p['id']}").json()
    assert after["budget"] == 5800 and after["due_date"] == "2027-02-06"
    assert any(t["title"] == "Change: Add Stripe payments" for t in after["tasks"])
    assert after["changes"][0]["status"] == "approved"
    # A decided change can't be decided again.
    assert client.post(f"/api/changes/{c['id']}/decide", json={"decision": "reject"}).status_code == 409


def test_change_request_rejected_leaves_project(client):
    p = _project(client)
    c = client.post(f"/api/projects/{p['id']}/changes", json={"title": "Dark mode", "hours": 6}).json()
    client.post(f"/api/changes/{c['id']}/decide", json={"decision": "reject"})
    after = client.get(f"/api/projects/{p['id']}").json()
    assert after["budget"] == 5000 and after["due_date"] == "2027-02-01"


# Production hardening ---------------------------------------------------------------------

def test_health_checks_database(client):
    r = client.get("/api/health").json()
    assert r["ok"] is True and r["database"] == "ok"


def test_rate_limit(client, monkeypatch):
    from app import ratelimit
    monkeypatch.setattr(ratelimit, "WRITE_LIMIT", (3, 60))
    h = {"x-forwarded-for": "203.0.113.9"}
    codes = [client.post("/api/notifications/read-all", headers=h).status_code for _ in range(4)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_postgres_url_normalized():
    from app.db import normalize_url
    assert normalize_url("postgres://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///x.db") == "sqlite:///x.db"


def test_setup_code_required_when_configured(monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import get_settings
    from app.db import Base, engine
    from app.main import app
    from app import ratelimit
    ratelimit.hits.clear()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(get_settings(), "setup_code", "let-me-in-123")
    with TestClient(app) as c:
        c.headers.update({"x-devpilot": "1"})
        assert c.get("/api/auth/status").json()["setup_code_required"] is True
        body = {"name": "Owner", "password": PASSWORD}
        assert c.post("/api/auth/setup", json={**body, "setup_code": "wrong"}).status_code == 403
        assert c.post("/api/auth/setup", json={**body, "setup_code": "let-me-in-123"}).status_code == 200


def test_long_text_is_trimmed_to_column(client):
    # Outside data (email subjects, page titles) skips API validation. PostgreSQL would reject it; the hook trims it.
    from app.db import SessionLocal
    from app.models import Lead
    db = SessionLocal()
    lead = Lead(company="c" * 900, industry="i" * 500)
    db.add(lead)
    db.commit()
    assert len(lead.company) == 200 and len(lead.industry) == 120
    db.close()


def test_gmail_connect_survives_restart_and_explains_errors(client, monkeypatch):
    from urllib.parse import parse_qs, unquote, urlparse
    import httpx

    r = client.put("/api/settings", json={"gmail.client_id": " 123-abc.apps.googleusercontent.com \n",
                                          "gmail.client_secret": " GOCSPX-secret\n"})
    assert r.status_code == 200
    url = client.get("/api/gmail/connect").json()["url"]
    q = parse_qs(urlparse(url).query)
    assert q["client_id"] == ["123-abc.apps.googleusercontent.com"]
    state = q["state"][0]
    gmail._used_states.clear()  # a restart wipes memory; the signed state must still be accepted

    posted = {}

    def fake_post(url, data=None, timeout=None):
        posted.update(data)
        return httpx.Response(401, json={"error": "invalid_client", "error_description": "Unauthorized"})

    monkeypatch.setattr(gmail.httpx, "post", fake_post)
    r = client.get(f"/api/gmail/callback?code=abc&state={state}", follow_redirects=False)
    assert posted["client_secret"] == "GOCSPX-secret"
    reason = unquote(r.headers["location"])
    assert "gmail=error" in reason and "client ID or client secret is wrong" in reason

    # The same state can't be replayed, and a forged one is rejected.
    r = client.get(f"/api/gmail/callback?code=abc&state={state}", follow_redirects=False)
    assert "expired" in unquote(r.headers["location"])
    assert not gmail.check_state(state[:-1] + ("0" if state[-1] != "0" else "1"))

    r = client.get("/api/gmail/callback?error=access_denied", follow_redirects=False)
    assert "test user" in unquote(r.headers["location"])


def test_gmail_rejects_non_google_client_id(client):
    client.put("/api/settings", json={"gmail.client_id": "my-project-name", "gmail.client_secret": "x"})
    r = client.get("/api/gmail/connect")
    assert r.status_code == 400 and "apps.googleusercontent.com" in r.json()["detail"]


def test_forgot_password_reset(client, monkeypatch):
    from app.config import get_settings
    client.post("/api/auth/logout")
    # No code configured: reset is off and says how to turn it on.
    r = client.post("/api/auth/reset-password", json={"reset_code": "anything", "new": "brand new password"})
    assert r.status_code == 400 and "DEVPILOT_RESET_CODE" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "setup_code", "server-owner-code-123")
    assert client.get("/api/auth/status").json()["reset_available"] is True
    r = client.post("/api/auth/reset-password", json={"reset_code": "wrong-code-xx", "new": "brand new password"})
    assert r.status_code == 403
    r = client.post("/api/auth/reset-password", json={"reset_code": " server-owner-code-123 ", "new": "brand new password"})
    assert r.status_code == 200
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/login", json={"password": "brand new password"}).status_code == 200


def test_gmail_credential_check(client, monkeypatch):
    import httpx
    client.put("/api/settings", json={"gmail.client_id": "1-a.apps.googleusercontent.com",
                                      "gmail.client_secret": "GOCSPX-abcdefgh1234"})
    hint = client.get("/api/settings").json()["gmail_credentials"]
    assert hint == {"client_id": "1-a.apps.googleusercontent.com", "secret_length": 19, "secret_end": "1234",
                    "secret_start": "GOCSPX-"}
    answers = iter([httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad Request"}),
                    httpx.Response(401, json={"error": "invalid_client", "error_description": "Unauthorized"})])
    monkeypatch.setattr(gmail.httpx, "post", lambda *a, **kw: next(answers))
    assert client.post("/api/gmail/check").json()["ok"] is True
    r = client.post("/api/gmail/check").json()
    assert r["ok"] is False and "1234" in r["message"]


def test_gmail_apps_script_bridge(client, monkeypatch):
    import httpx
    code = client.get("/api/gmail/script").json()["code"]
    assert "DEVPILOT_KEY" in code and "__KEY__" not in code
    key = code.split('const DEVPILOT_KEY = "')[1].split('"')[0]
    gmail._token_cache.clear()

    r = client.post("/api/gmail/script/connect", json={"url": "https://example.com/exec"})
    assert r.status_code == 400 and "script.google.com" in r.json()["detail"]

    seen = {}

    def fake_post(url, json=None, **kw):
        seen["key"] = json["key"]
        if json["key"] != key:
            return httpx.Response(200, json={"error": "wrong key"})
        return httpx.Response(200, json={"token": "ya29.test", "email": "me@gmail.com"})

    def fake_get(url, params=None, headers=None, timeout=None):
        assert headers["Authorization"] == "Bearer ya29.test"
        return httpx.Response(200, json={"emailAddress": "me@gmail.com"})

    monkeypatch.setattr(gmail.httpx, "post", fake_post)
    monkeypatch.setattr(gmail.httpx, "get", fake_get)
    url = "https://script.google.com/macros/s/AKfy123/exec"
    r = client.post("/api/gmail/script/connect", json={"url": url})
    assert r.status_code == 200 and r.json()["address"] == "me@gmail.com"
    assert seen["key"] == key
    from app.db import SessionLocal
    db = SessionLocal()
    assert gmail.connected(db)
    gmail._token_cache.clear()
    assert gmail._access_token(db) == "ya29.test"  # fresh token comes from the script, no refresh token needed
    db.close()
    # The bridge settings can't be changed through the generic settings endpoint.
    client.put("/api/settings", json={"gmail.script_url": "https://evil.example/exec"})
    db = SessionLocal()
    from app.services import settings_store as ss
    assert ss.get(db, "gmail.script_url") == url
    db.close()
    assert client.post("/api/gmail/disconnect").status_code == 200
    db = SessionLocal()
    assert not gmail.connected(db)
    db.close()

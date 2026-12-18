from datetime import date, datetime, timedelta
import httpx

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import (LEAD_STATUSES, AIUsage, Approval, AuditLog, Conversation, Expense, Invoice, Lead, Message,
                      Notification, OwnerProfile, PortfolioEntry, Project, Service, now)
from ..security import require_owner
from ..serialize import row
from ..services import ai, gmail, notify
from ..services import backup as backups
from ..services import discovery, pipeline
from ..services import settings_store as ss
from ..services.policy import INTENTS

router = APIRouter(prefix="/api", tags=["system"])
owner_only = [Depends(require_owner)]


def _week_start(d: date) -> date:
    return d - timedelta(days=d.weekday())


@router.get("/dashboard", dependencies=owner_only)
def dashboard(db: Session = Depends(get_db)):
    today = date.today()
    month_start = today.replace(day=1)
    weeks = [_week_start(today) - timedelta(weeks=i) for i in range(7, -1, -1)]
    since = datetime.combine(weeks[0], datetime.min.time())
    series = {w.isoformat(): {"week": w.isoformat(), "leads": 0, "sent": 0, "replies": 0} for w in weeks}
    for (ts,) in db.query(Lead.created_at).filter(Lead.created_at >= since):
        series[_week_start(ts.date()).isoformat()]["leads"] += 1
    for (ts,) in db.query(Message.sent_at).filter(Message.status == "sent", Message.sent_at >= since):
        series[_week_start(ts.date()).isoformat()]["sent"] += 1
    for (ts,) in db.query(Message.created_at).filter(Message.direction == "in", Message.created_at >= since):
        series[_week_start(ts.date()).isoformat()]["replies"] += 1

    revenue_month = float(db.query(func.coalesce(func.sum(Invoice.amount), 0))
                          .filter(Invoice.status == "paid", Invoice.paid_on >= month_start).scalar() or 0)
    pending = db.query(Approval).filter(Approval.status == "pending").order_by(Approval.id.desc())
    owner = db.query(OwnerProfile).first()
    checklist = [
        {"key": "profile", "label": "Describe what you do", "hint": "Headline, skills and hourly rate",
         "done": bool(owner and owner.headline and owner.skills), "href": "/profile"},
        {"key": "service", "label": "Add a service you sell", "hint": "Used when pricing work",
         "done": db.query(Service).count() > 0, "href": "/profile#services"},
        {"key": "portfolio", "label": "Add a verified portfolio project", "hint": "Outreach only cites verified work",
         "done": db.query(PortfolioEntry).filter(PortfolioEntry.verified.is_(True)).count() > 0,
         "href": "/profile#portfolio"},
        {"key": "lead", "label": "Add your first lead", "hint": "One at a time or import a CSV",
         "done": db.query(Lead).count() > 0, "href": "/leads"},
        {"key": "gmail", "label": "Connect Gmail", "hint": "To send approved emails and read replies",
         "done": gmail.connected(db), "href": "/settings#gmail"},
        {"key": "ai", "label": "Choose an AI provider", "hint": "Optional: OpenAI or Gemini",
         "done": ai.active_provider(db) != "none", "href": "/settings#ai"},
    ]
    return {
        "owner": owner.name if owner else "",
        "metrics": {
            "qualified_leads": db.query(Lead).filter(Lead.status == "qualified").count(),
            "needs_you": pending.count(),
            "active_projects": db.query(Project).filter(Project.status.in_(["active", "review", "planning"])).count(),
            "revenue_month": revenue_month,
            "currency": owner.currency if owner else "USD",
        },
        "activity": list(series.values()),
        "pipeline": {s: db.query(Lead).filter(Lead.status == s).count() for s in LEAD_STATUSES},
        "approvals": [row(a) for a in pending.limit(5).all()],
        "recent": [row(a) for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(10).all()],
        "checklist": checklist,
        "system": {"gmail": gmail.connected(db), "gmail_address": ss.get(db, "gmail.address"),
                   "last_sync": ss.get(db, "gmail.last_sync"), "ai": ai.budget_status(db),
                   "conversations_need_you": db.query(Conversation).filter(Conversation.status == "needs_you").count()},
    }


@router.get("/analytics", dependencies=owner_only)
def analytics(db: Session = Depends(get_db)):
    contacted = db.query(Lead).filter(Lead.status.in_(["contacted", "replied", "won", "lost"])).count()
    replied = db.query(Lead).filter(Lead.status.in_(["replied", "won", "lost"])).count()
    won = db.query(Lead).filter(Lead.status == "won").count()
    lost = db.query(Lead).filter(Lead.status == "lost").count()
    months = []
    d = date.today().replace(day=1)
    for _ in range(6):
        months.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    months.reverse()
    money = []
    for m in months:
        nxt = (m + timedelta(days=32)).replace(day=1)
        rev = db.query(func.coalesce(func.sum(Invoice.amount), 0)).filter(
            Invoice.status == "paid", Invoice.paid_on >= m, Invoice.paid_on < nxt).scalar() or 0
        exp = db.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
            Expense.spent_on >= m, Expense.spent_on < nxt).scalar() or 0
        money.append({"month": m.isoformat(), "revenue": float(rev), "expenses": float(exp)})
    sources = db.query(Lead.source, func.count(Lead.id)).group_by(Lead.source).all()
    intents = (db.query(Message.intent, func.count(Message.id)).filter(Message.direction == "in", Message.intent != "")
               .group_by(Message.intent).all())
    auto = db.query(Message).filter(Message.kind == "reply", Message.status == "sent").all()
    auto_count = sum(1 for m in auto if (m.policy or {}).get("auto_sent"))
    outstanding = float(db.query(func.coalesce(func.sum(Invoice.amount), 0)).filter(Invoice.status == "sent").scalar() or 0)
    return {
        "funnel": [
            {"stage": "Leads", "count": db.query(Lead).count()},
            {"stage": "Qualified", "count": db.query(Lead).filter(Lead.score >= 50).count()},
            {"stage": "Contacted", "count": contacted},
            {"stage": "Replied", "count": replied},
            {"stage": "Won", "count": won},
        ],
        "rates": {"reply_rate": (replied / contacted) if contacted else None,
                  "win_rate": (won / (won + lost)) if (won + lost) else None},
        "money": money,
        "outstanding": outstanding,
        "sources": [{"source": s, "count": c} for s, c in sources],
        "intents": [{"intent": i, "label": INTENTS.get(i, i), "count": c} for i, c in intents],
        "replies": {"auto": auto_count, "by_you": len(auto) - auto_count},
        "ai_usage": ai.usage_by_day(db),
        "ai_budget": ai.budget_status(db),
        "ai_calls": db.query(AIUsage).count(),
    }


# ------------------------------------------------------------------ notifications

@router.get("/notifications", dependencies=owner_only)
def list_notifications(db: Session = Depends(get_db)):
    items = db.query(Notification).order_by(Notification.id.desc()).limit(100).all()
    return {"items": [row(n) for n in items], "unread": db.query(Notification).filter(Notification.read.is_(False)).count()}


@router.post("/notifications/read-all", dependencies=owner_only)
def read_all(db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.read.is_(False)).update({"read": True})
    db.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/read", dependencies=owner_only)
def read_one(nid: int, db: Session = Depends(get_db)):
    n = db.get(Notification, nid)
    if n:
        n.read = True
        db.commit()
    return {"ok": True}


@router.post("/notifications/{nid}/resend", dependencies=owner_only)
def resend(nid: int, db: Session = Depends(get_db)):
    n = db.get(Notification, nid) or _404()
    notify.deliver(db, n)
    db.commit()
    return row(n)


# ------------------------------------------------------------------ settings

@router.get("/settings", dependencies=owner_only)
def get_settings_api(db: Session = Depends(get_db)):
    return {"values": ss.public_settings(db), "intents": INTENTS, "gmail_redirect_uri": gmail.redirect_uri(),
            "gmail_credentials": gmail.credentials_hint(db)}


LOCKED = {"outreach.require_approval", "gmail.address", "gmail.last_sync", "gmail.refresh_token",
          "gmail.script_url", "gmail.script_key",
          "autopilot.last_run", "local.cursor"}


@router.put("/settings", dependencies=owner_only)
def put_settings(values: dict, db: Session = Depends(get_db)):
    for k, v in values.items():
        if k in LOCKED or (k not in ss.DEFAULTS and k not in ss.SECRET_KEYS):
            continue
        default = ss.DEFAULTS.get(k)
        if isinstance(default, bool):
            v = bool(v)
        elif isinstance(default, (int, float)) and not isinstance(default, bool):
            try:
                v = type(default)(v)
            except (TypeError, ValueError):
                raise HTTPException(400, f"{k} must be a number")
        if k == "ai.provider" and v not in ("none", "openai", "gemini"):
            raise HTTPException(400, "Provider must be none, openai or gemini")
        if k == "replies.allowed_intents":
            v = [i for i in (v or []) if i in INTENTS]
        if k == "autopilot.sources":
            v = [s for s in (v or []) if s in pipeline.ALL_SOURCES]
        if k == "local.auto_categories":
            v = [c for c in (v or []) if c in discovery.LOCAL_CATEGORIES]
        if k == "local.auto_areas":
            v = v.splitlines() if isinstance(v, str) else (v or [])
            v = [str(a).strip()[:200] for a in v if str(a).strip()][:20]
        if k == "local.per_run":
            v = max(1, min(4, int(v)))
        if k == "autopilot.runs_per_day" and v not in (1, 2, 4):
            raise HTTPException(400, "Autopilot can run 1, 2 or 4 times a day")
        if k == "autopilot.dex_min_liquidity":
            v = max(0, int(v))
        if k == "local.category" and v not in discovery.LOCAL_CATEGORIES:
            raise HTTPException(400, "Unknown business type")
        if k == "local.radius_km":
            v = max(1, min(30, int(v)))
        if k == "autopilot.max_new_leads":
            v = max(1, min(100, int(v)))
        if k == "replies.min_confidence":
            v = max(0.5, min(1.0, float(v)))
        if k in ss.SECRET_KEYS and v == "__keep__":
            continue
        if k in ("gmail.client_id", "gmail.client_secret"):
            v = "".join(str(v or "").split())
        ss.put(db, k, v)
    db.commit()
    return get_settings_api(db)


class ProviderIn(BaseModel):
    provider: str


@router.post("/settings/ai/test", dependencies=owner_only)
def test_ai(data: ProviderIn, db: Session = Depends(get_db)):
    try:
        reply = ai.test_provider(db, data.provider)
    except ai.AIUnavailable as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "reply": reply}


@router.post("/settings/telegram/find-chat", dependencies=owner_only)
def telegram_find(db: Session = Depends(get_db)):
    token = ss.get(db, "notify.telegram_token")
    if not token:
        raise HTTPException(400, "Save your bot token first")
    try:
        chat = notify.telegram_find_chat(token)
    except RuntimeError as e:
        raise HTTPException(400, str(e)) from e
    ss.put(db, "notify.telegram_chat_id", chat)
    db.commit()
    return {"chat_id": chat}


@router.post("/settings/notify/test", dependencies=owner_only)
def notify_test(db: Session = Depends(get_db)):
    n = notify.push(db, "Test notification", "If you can read this, notifications work.", "action")
    db.commit()
    return row(n)


@router.get("/gmail/connect", dependencies=owner_only)
def gmail_connect(db: Session = Depends(get_db)):
    try:
        return {"url": gmail.auth_url(db)}
    except gmail.GmailError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/gmail/script", dependencies=owner_only)
def gmail_script(db: Session = Depends(get_db)):
    return {"code": gmail.script_source(db)}


class ScriptConnectIn(BaseModel):
    url: str


@router.post("/gmail/script/connect", dependencies=owner_only)
def gmail_script_connect(data: ScriptConnectIn, db: Session = Depends(get_db)):
    try:
        return {"address": gmail.connect_script(db, data.url)}
    except gmail.GmailError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/gmail/check", dependencies=owner_only)
def gmail_check(db: Session = Depends(get_db)):
    try:
        return gmail.check_credentials(db)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Couldn't reach Google: {e}") from e


@router.get("/gmail/callback")
def gmail_callback(code: str = "", state: str = "", error: str = "", error_description: str = "",
                   db: Session = Depends(get_db)):
    # Reached by Google's redirect. Protected by the signed one-time `state` value created in /gmail/connect.
    from urllib.parse import quote
    front = get_settings().frontend_origin.rstrip("/")
    if error or not code:
        reason = gmail.explain_google_error(error, error_description[:150]) if error else "Sign-in was cancelled"
        return RedirectResponse(f"{front}/settings?gmail=error&reason={quote(reason)}#gmail")
    try:
        gmail.finish_auth(db, code, state)
    except gmail.GmailError as e:
        return RedirectResponse(f"{front}/settings?gmail=error&reason={quote(str(e))}#gmail")
    return RedirectResponse(f"{front}/settings?gmail=connected#gmail")


@router.post("/gmail/disconnect", dependencies=owner_only)
def gmail_disconnect(db: Session = Depends(get_db)):
    gmail.disconnect(db)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ audit & backup

@router.get("/audit", dependencies=owner_only)
def audit_log(limit: int = 200, db: Session = Depends(get_db)):
    return [row(a) for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000)).all()]


@router.post("/backup", dependencies=owner_only)
def backup():
    try:
        return backups.make_backup()
    except backups.BackupUnsupported as e:
        raise HTTPException(400, str(e)) from e


@router.get("/backups", dependencies=owner_only)
def list_backups():
    return backups.list_backups()


def _404():
    raise HTTPException(404, "Not found")

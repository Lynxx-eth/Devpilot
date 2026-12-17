"""Notifications: always stored in the dashboard; optionally pushed to Telegram and email."""
from __future__ import annotations

from datetime import timedelta

import httpx
from sqlalchemy.orm import Session

from ..models import Notification, now
from . import gmail
from . import settings_store as ss


def telegram_send(token: str, chat_id: str, text: str) -> None:
    r = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage",
                   json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}, timeout=15)
    if r.status_code >= 400:
        raise RuntimeError(f"Telegram error {r.status_code}: {r.text[:150]}")


def telegram_find_chat(token: str) -> str:
    """After the owner sends any message to their bot, return that chat's id."""
    r = httpx.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=15)
    if r.status_code >= 400:
        raise RuntimeError("Telegram rejected the bot token")
    for upd in reversed(r.json().get("result", [])):
        chat = (upd.get("message") or {}).get("chat") or {}
        if chat.get("id"):
            return str(chat["id"])
    raise RuntimeError("No messages found. Send any message to your bot in Telegram, then try again")


def push(db: Session, title: str, body: str = "", level: str = "info", link: str = "",
         dedupe_key: str = "", channels: bool = True) -> Notification | None:
    if dedupe_key:
        recent = (db.query(Notification).filter(Notification.dedupe_key == dedupe_key,
                                                Notification.created_at >= now() - timedelta(hours=6)).first())
        if recent:
            return None
    n = Notification(title=title, body=body, level=level, link=link, dedupe_key=dedupe_key, deliveries={})
    db.add(n)
    db.flush()
    if channels and level in ("action", "warning", "success"):
        deliver(db, n)
    return n


def deliver(db: Session, n: Notification) -> None:
    deliveries = dict(n.deliveries or {})
    text = f"DevPilot: {n.title}\n\n{n.body}".strip()
    if ss.get(db, "notify.telegram_enabled"):
        token, chat = ss.get(db, "notify.telegram_token"), ss.get(db, "notify.telegram_chat_id")
        if token and chat:
            try:
                telegram_send(token, chat, text)
                deliveries["telegram"] = "sent"
            except Exception as e:  # noqa: BLE001  record and keep going
                deliveries["telegram"] = f"failed: {e}"[:200]
        else:
            deliveries["telegram"] = "failed: bot token or chat id missing"
    if ss.get(db, "notify.email_enabled"):
        me = ss.get(db, "gmail.address")
        if me and gmail.connected(db):
            try:
                gmail.send(db, to=me, subject=f"[DevPilot] {n.title}", body=text)
                deliveries["email"] = "sent"
            except Exception as e:  # noqa: BLE001
                deliveries["email"] = f"failed: {e}"[:200]
        else:
            deliveries["email"] = "failed: Gmail not connected"
    n.deliveries = deliveries

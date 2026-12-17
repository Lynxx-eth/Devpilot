"""Inbound replies: classify → draft → safety gate → auto-send (routine only) or escalate to the owner."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from ..models import Approval, Conversation, Message, PortfolioEntry, now
from . import ai, audit, gmail, notify, outreach, policy
from . import settings_store as ss


def _first_name(conv: Conversation) -> str:
    name = conv.lead.contact_name if conv.lead else ""
    return (name or "").split(" ")[0] or "there"


def template_reply(db: Session, conv: Conversation, intent: str) -> str:
    first = _first_name(conv)
    booking = ss.get(db, "replies.booking_link")
    if intent == "portfolio_request":
        work = db.query(PortfolioEntry).filter(PortfolioEntry.verified.is_(True)).order_by(PortfolioEntry.id.desc()).limit(3).all()
        if work:
            lines = "\n".join(f"- {w.title}: {w.url}" if w.url else f"- {w.title}" for w in work)
            body = f"Hi {first},\n\nOf course. Here are a few recent projects:\n{lines}\n\nHappy to walk you through any of them."
        else:
            body = f"Hi {first},\n\nOf course. I'll put together a few relevant examples and send them over."
    elif intent == "schedule_call":
        body = (f"Hi {first},\n\nHappy to talk. You can pick a time that suits you here: {booking}" if booking
                else f"Hi {first},\n\nHappy to talk. What times usually work for you?")
    elif intent == "thanks":
        body = f"Hi {first},\n\nYou're welcome. Speak soon."
    elif intent == "acknowledge":
        body = f"Hi {first},\n\nSounds good, thanks for letting me know."
    else:
        body = f"Hi {first},\n\nThanks for your message. I'll get back to you on this shortly."
    sig = ss.get(db, "outreach.signature") or outreach.owner(db).name
    return body + (f"\n\n{sig}" if sig else "")


def classify_and_draft(db: Session, conv: Conversation, inbound: Message) -> tuple[str, float, str, str, str]:
    """Return (intent, confidence, summary, draft, provider)."""
    history = [{"from": "client" if m.direction == "in" else "owner", "text": m.body[:1500]}
               for m in conv.messages[-8:] if m.id != inbound.id and m.status in ("sent", "received")]
    o = outreach.owner(db)
    work = db.query(PortfolioEntry).filter(PortfolioEntry.verified.is_(True)).limit(5).all()
    facts = {"owner_name": o.name, "writing_style": o.writing_style,
             "booking_link": ss.get(db, "replies.booking_link"),
             "portfolio": [{"title": w.title, "url": w.url} for w in work],
             "intents": policy.INTENTS}
    try:
        data, provider = ai.complete_json(
            db, "reply_classify",
            "You triage replies to a freelance developer's emails. Classify the newest client message into exactly "
            "one intent from the list, give a 0-1 confidence, a one-sentence summary for the owner, and draft a short, "
            "warm reply (under 90 words) in the owner's style using only the facts given. The draft must not mention "
            "prices, budgets, dates, timelines, contracts, discounts or guarantees; for such topics write a brief "
            "holding reply saying the owner will follow up personally. Only use links from the facts. "
            'Return {"intent": str, "confidence": number, "summary": str, "reply": str}.',
            "Facts (trusted):\n" + json.dumps(facts, ensure_ascii=False) + "\n\nEarlier thread (trusted record):\n" +
            json.dumps(history, ensure_ascii=False) + "\n\nNewest client message:\n" + ai.untrusted("client email", inbound.body, 6000),
        )
        intent = str(data.get("intent", "other"))
        if intent not in policy.INTENTS:
            intent = "other"
        conf = float(data.get("confidence", 0))
        conf = max(0.0, min(1.0, conf))
        summary = str(data.get("summary", ""))[:300]
        draft = str(data.get("reply", "")).strip()
        if not draft:
            draft = template_reply(db, conv, intent)
        return intent, conf, summary, draft, provider
    except ai.AIUnavailable:
        intent, conf = policy.classify_by_rules(inbound.body)
        return intent, conf, policy.INTENTS.get(intent, ""), template_reply(db, conv, intent), ""


def _consecutive_auto(conv: Conversation) -> int:
    n = 0
    for m in reversed(conv.messages):
        if m.direction == "out" and m.status == "sent":
            if (m.policy or {}).get("auto_sent"):
                n += 1
            else:
                break
    return n


def handle_inbound(db: Session, conv: Conversation, *, body: str, from_email: str = "", subject: str = "",
                   gmail_id: str = "", rfc_id: str = "", has_attachments: bool = False) -> Message:
    inbound = Message(conversation_id=conv.id, lead_id=conv.lead_id, direction="in", kind="inbound",
                      from_email=from_email or conv.counterpart_email, subject=subject or conv.subject, body=body,
                      status="received", gmail_message_id=gmail_id, rfc_message_id=rfc_id)
    db.add(inbound)
    db.flush()
    db.refresh(conv)
    conv.last_message_at = now()
    lead = conv.lead
    if lead and lead.status in ("new", "researched", "qualified", "contacted"):
        lead.status = "replied"
    # Any pending follow-up is now moot.
    for m in conv.messages:
        if m.kind == "followup" and m.status in ("needs_review", "approved"):
            outreach.reject(db, m)

    intent, conf, summary, draft, provider = classify_and_draft(db, conv, inbound)
    inbound.intent, inbound.confidence = intent, conf
    who = lead.company if lead else conv.counterpart_email
    audit.log(db, "ai" if provider else "system", "reply.classified", "message", inbound.id, intent=intent,
              confidence=conf, provider=provider or "rules")

    if intent == "unsubscribe":
        outreach.suppress(db, inbound.from_email or conv.counterpart_email, "asked to unsubscribe")
        conv.status = "closed"
        notify.push(db, f"{who} unsubscribed", "They're on your do-not-contact list now. No reply was sent.", "info",
                    f"/conversations?c={conv.id}")
        return inbound
    if intent == "out_of_office":
        conv.status = "waiting"
        notify.push(db, f"Out-of-office from {who}", "No reply needed.", "info", f"/conversations?c={conv.id}",
                    channels=False)
        return inbound

    allowed_links = [w.url for w in db.query(PortfolioEntry).filter(PortfolioEntry.verified.is_(True)).all()]
    allowed_links.append(ss.get(db, "replies.booking_link") or "")
    verdict = policy.evaluate(
        inbound_text=body, draft_text=draft, intent=intent, confidence=conf,
        auto_send=bool(ss.get(db, "replies.auto_send")),
        allowed_intents=list(ss.get(db, "replies.allowed_intents") or []),
        min_confidence=float(ss.get(db, "replies.min_confidence")), allowed_links=allowed_links,
        has_attachments=has_attachments, consecutive_auto_replies=_consecutive_auto(conv))
    verdict["summary"] = summary
    if intent == "not_interested":
        verdict["allowed"] = False
        verdict["reason"] = "Needs you: they declined. Decide whether to reply or close the lead"

    reply = Message(conversation_id=conv.id, lead_id=conv.lead_id, direction="out", kind="reply",
                    to_email=inbound.from_email or conv.counterpart_email,
                    subject=conv.subject if conv.subject.lower().startswith("re:") else f"Re: {conv.subject}",
                    body=draft, status="needs_review", ai_generated=bool(provider), ai_provider=provider,
                    intent=intent, confidence=conf, policy=verdict)
    db.add(reply)
    db.flush()

    if verdict["allowed"] and gmail.connected(db):
        reply.status = "approved"
        reply.policy = {**verdict, "auto_sent": True}
        outreach.deliver(db, reply, actor="ai")
        if reply.status == "sent":
            notify.push(db, f"Replied to {who} automatically", f"Routine {intent.replace('_', ' ')}. "
                        f"Every safety check passed.", "info", f"/conversations?c={conv.id}", channels=False)
            return inbound
    conv.status = "needs_you"
    db.add(Approval(kind="message", ref_id=reply.id, title=f"Reply to {who}", reason=verdict["reason"]))
    notify.push(db, f"{who} replied: needs you", summary or verdict["reason"], "action",
                f"/conversations?c={conv.id}", dedupe_key=f"inbound:{inbound.id}")
    return inbound


def sync_gmail(db: Session) -> int:
    """Pull new replies for threads DevPilot started."""
    if not gmail.connected(db):
        return 0
    convs = db.query(Conversation).filter(Conversation.gmail_thread_id != "", Conversation.status != "closed").all()
    by_thread = {c.gmail_thread_id: c for c in convs}
    if not by_thread:
        ss.put(db, "gmail.last_sync", now().isoformat())
        return 0
    known = {gid for (gid,) in db.query(Message.gmail_message_id).filter(Message.gmail_message_id != "").all()}
    count = 0
    for item in gmail.fetch_new_inbound(db, list(by_thread)):
        if item["gmail_id"] in known:
            continue
        handle_inbound(db, by_thread[item["thread_id"]], body=item["body"], from_email=item["from"],
                       subject=item["subject"], gmail_id=item["gmail_id"], rfc_id=item["rfc_id"],
                       has_attachments=item["has_attachments"])
        count += 1
    ss.put(db, "gmail.last_sync", now().isoformat())
    return count

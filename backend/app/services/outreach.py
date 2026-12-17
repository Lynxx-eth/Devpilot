"""Outreach: draft → owner approval → send → follow-ups. Cold outreach never sends without approval."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import Approval, Conversation, Lead, Message, OwnerProfile, PortfolioEntry, Suppression, now
from . import ai, audit, gmail, notify
from . import settings_store as ss


class OutreachBlocked(Exception):
    pass


def owner(db: Session) -> OwnerProfile:
    return db.query(OwnerProfile).first() or OwnerProfile(name="")


def is_suppressed(db: Session, email: str) -> bool:
    return bool(email) and db.query(Suppression).filter(Suppression.email == email.lower().strip()).first() is not None


def suppress(db: Session, email: str, reason: str = "opt-out") -> None:
    email = (email or "").lower().strip()
    if email and not is_suppressed(db, email):
        db.add(Suppression(email=email, reason=reason))
    for lead in db.query(Lead).filter(Lead.email == email).all():
        lead.status = "opted_out"
    pending = (db.query(Message).filter(Message.to_email == email,
                                        Message.status.in_(["draft", "needs_review", "approved", "scheduled"])).all())
    for m in pending:
        m.status = "cancelled"
        m.error = "Recipient opted out"
        _close_approval(db, "message", m.id, "rejected")


def relevant_portfolio(db: Session, lead: Lead, limit: int = 2) -> list[PortfolioEntry]:
    entries = db.query(PortfolioEntry).filter(PortfolioEntry.verified.is_(True)).all()
    ind = (lead.industry or "").lower()
    entries.sort(key=lambda e: (e.industry.lower() != ind if ind else True, -e.id))
    return entries[:limit]


def footer(db: Session) -> str:
    sig = ss.get(db, "outreach.signature") or owner(db).name
    unsub = ss.get(db, "outreach.unsubscribe_line")
    return f"\n\n{sig}\n\n{unsub}".rstrip()


SOURCE_INTRO = {
    "hn_hiring": "I saw {company}'s post in Hacker News' Who is hiring thread. If a contract developer could help "
                 "while you hire, I'd like to be useful.",
    "show_hn": "I saw {company} on Show HN and took a look at the site.",
    "defillama": "I came across {company} on DefiLlama and took a look at the site.",
    "maps": "I came across {company} while looking at local businesses in your area.",
    "dexscreener": "I came across {company} on DEX Screener and had a look at the project.",
    "job_boards": "I saw that {company} is hiring and I'd like to help, as a contractor.",
}


def _template_draft(db: Session, lead: Lead, follow_up_step: int = 0) -> tuple[str, str]:
    o = owner(db)
    first = (lead.contact_name or "").split(" ")[0] or "there"
    analysis = lead.analyses[0] if lead.analyses else None
    opp = (analysis.opportunities[0] if analysis and analysis.opportunities else "")
    if not lead.website:
        opp = f"There doesn't seem to be a website for {lead.company}, so people searching online only see a map listing."
    work = relevant_portfolio(db, lead)
    if follow_up_step:
        subject = f"Re: {lead.company}"
        body = (f"Hi {first},\n\nJust floating my last note back to the top of your inbox. "
                f"If improving {lead.company}'s site or tools is on your list this quarter, I'd be glad to share ideas.")
        return subject, body
    subject = f"An idea for {lead.company}"
    intro = SOURCE_INTRO.get(lead.source, "I took a look at {company}'s website.").format(company=lead.company)
    lines = [f"Hi {first},", "",
             f"I'm {o.name or 'a freelance developer'}{(', ' + o.headline) if o.headline else ''}. {intro}"]
    if opp:
        lines.append(f"One thing stood out: {opp[0].lower() + opp[1:]}")
    if work:
        lines += ["", "Some related work I've done:"]
        lines += [f"- {w.title}{(' (' + w.url + ')') if w.url else ''}" for w in work]
    lines += ["", "Would a short call to see if I can help be useful?"]
    return subject, "\n".join(lines)


def _ai_draft(db: Session, lead: Lead, follow_up_step: int = 0) -> tuple[str, str, str]:
    o = owner(db)
    analysis = lead.analyses[0] if lead.analyses else None
    work = relevant_portfolio(db, lead, 3)
    facts = {
        "owner": {"name": o.name, "headline": o.headline, "skills": o.skills, "bio": o.bio[:600]},
        "writing_style": o.writing_style,
        "verified_portfolio": [{"title": w.title, "summary": w.summary[:300], "contribution": w.contribution[:300],
                                "url": w.url, "industry": w.industry} for w in work],
        "lead": {"company": lead.company, "contact": lead.contact_name, "industry": lead.industry,
                 "country": lead.country, "kind": lead.kind,
                 "found_via": {"hn_hiring": "their job post in Hacker News 'Who is hiring'",
                               "show_hn": "their Show HN launch post", "defillama": "their DefiLlama listing",
                               "maps": "their map listing as a local business",
                               "dexscreener": "their token listing on DEX Screener",
                               "job_boards": "their job post on " + ((lead.details or {}).get("board") or "a job board")}
                 .get(lead.source, "their website")},
        "website_findings": (analysis.opportunities if analysis else [])
        or (["They have no website; people searching online only find their map listing."] if not lead.website else []),
        "follow_up_number": follow_up_step,
    }
    import json
    data, provider = ai.complete_json(
        db, "outreach_draft",
        "You write short, individual cold emails for a freelance developer. 90-140 words. Plain text. "
        "Use only the facts provided. Never invent experience, clients, results or numbers. "
        "Mention at most one specific observation about their website. No prices, no deadlines, no discounts. "
        "Do not include a signature or unsubscribe line (they are added automatically). "
        "For a follow-up (follow_up_number > 0) write 40-70 words that add one new useful thought. "
        'Return {"subject": str, "body": str}.',
        "Facts (trusted, from the owner):\n" + json.dumps(facts, ensure_ascii=False) + "\n\n" +
        (ai.untrusted("prospect website text", (analysis.summary or analysis.description) if analysis else "", 3000))
        + ("\n\n" + ai.untrusted("where we found them (their own post or listing)", lead.notes, 1500)
           if lead.source in SOURCE_INTRO and lead.notes else ""),
    )
    subject = str(data.get("subject", "")).strip()[:200]
    body = str(data.get("body", "")).strip()
    if not subject or not body:
        raise ai.AIUnavailable("AI draft was empty")
    return subject, body, provider


def draft_outreach(db: Session, lead: Lead, follow_up_step: int = 0, conversation: Conversation | None = None) -> Message:
    if not lead.email:
        raise OutreachBlocked("This lead has no email address")
    if is_suppressed(db, lead.email) or lead.status == "opted_out":
        raise OutreachBlocked("This contact opted out. DevPilot won't email them")
    try:
        subject, body, provider = _ai_draft(db, lead, follow_up_step)
        ai_gen = True
    except ai.AIUnavailable:
        subject, body = _template_draft(db, lead, follow_up_step)
        provider, ai_gen = "", False
    if conversation is not None and follow_up_step:
        subject = conversation.subject if conversation.subject.lower().startswith("re:") else f"Re: {conversation.subject}"
    msg = Message(lead_id=lead.id, conversation_id=conversation.id if conversation else None, direction="out",
                  kind="followup" if follow_up_step else "outreach", to_email=lead.email, subject=subject,
                  body=body + footer(db), status="needs_review", ai_generated=ai_gen, ai_provider=provider,
                  follow_up_step=follow_up_step)
    db.add(msg)
    db.flush()
    label = "Follow-up" if follow_up_step else "First email"
    db.add(Approval(kind="message", ref_id=msg.id, title=f"{label} to {lead.company}",
                    reason="Cold outreach always needs your approval before it's sent."))
    audit.log(db, "ai" if ai_gen else "system", "outreach.drafted", "message", msg.id, lead=lead.company,
              provider=provider or "template")
    return msg


def _close_approval(db: Session, kind: str, ref_id: int, status: str) -> None:
    for a in db.query(Approval).filter(Approval.kind == kind, Approval.ref_id == ref_id,
                                       Approval.status == "pending").all():
        a.status = status
        a.decided_at = now()


def sent_today(db: Session) -> int:
    start = now().replace(hour=0, minute=0, second=0, microsecond=0)
    return (db.query(Message).filter(Message.direction == "out", Message.kind.in_(["outreach", "followup"]),
                                     Message.status == "sent", Message.sent_at >= start).count())


def ensure_conversation(db: Session, msg: Message) -> Conversation:
    if msg.conversation_id:
        return db.get(Conversation, msg.conversation_id)
    conv = Conversation(lead_id=msg.lead_id, subject=msg.subject, counterpart_email=msg.to_email, status="waiting")
    db.add(conv)
    db.flush()
    msg.conversation_id = conv.id
    return conv


def deliver(db: Session, msg: Message, actor: str = "owner") -> str:
    """Send an approved message via Gmail. Returns the resulting status."""
    if is_suppressed(db, msg.to_email):
        msg.status, msg.error = "cancelled", "Recipient opted out"
        return msg.status
    if msg.kind in ("outreach", "followup"):
        cap = int(ss.get(db, "outreach.daily_send_cap"))
        if sent_today(db) >= cap:
            msg.status, msg.error = "approved", f"Daily send cap ({cap}) reached. It will go out tomorrow"
            return msg.status
    conv = ensure_conversation(db, msg)
    if not gmail.connected(db):
        msg.status = "approved"
        msg.error = "Gmail isn't connected. Copy this email and send it yourself, then click Mark as sent"
        return msg.status
    in_reply_to = ""
    if conv.messages:
        inbound = [m for m in conv.messages if m.direction == "in" and m.rfc_message_id]
        in_reply_to = inbound[-1].rfc_message_id if inbound else ""
    try:
        res = gmail.send(db, to=msg.to_email, subject=msg.subject, body=msg.body,
                         thread_id=conv.gmail_thread_id, in_reply_to=in_reply_to)
    except gmail.GmailError as e:
        msg.status, msg.error = "failed", str(e)
        notify.push(db, "An email failed to send", f"To {msg.to_email}: {e}", "warning", f"/outreach?m={msg.id}",
                    dedupe_key=f"sendfail:{msg.id}")
        return msg.status
    mark_sent(db, msg, conv, res["id"], res["thread_id"], res["rfc_id"], actor)
    return msg.status


def mark_sent(db: Session, msg: Message, conv: Conversation | None = None, gmail_id: str = "", thread_id: str = "",
              rfc_id: str = "", actor: str = "owner") -> None:
    conv = conv or ensure_conversation(db, msg)
    msg.status, msg.error, msg.sent_at = "sent", "", now()
    msg.gmail_message_id, msg.rfc_message_id = gmail_id, rfc_id
    if thread_id and not conv.gmail_thread_id:
        conv.gmail_thread_id = thread_id
    conv.last_message_at = now()
    if msg.kind in ("outreach", "followup"):
        conv.status = "waiting"
        if msg.lead and msg.lead.status in ("new", "researched", "qualified"):
            msg.lead.status = "contacted"
    else:
        conv.status = "open"
    audit.log(db, actor, "message.sent", "message", msg.id, to=msg.to_email, kind=msg.kind)


def approve(db: Session, msg: Message, subject: str | None = None, body: str | None = None) -> str:
    if msg.status not in ("needs_review", "draft", "failed", "approved"):
        raise OutreachBlocked(f"This message is already {msg.status}")
    edited = False
    if subject is not None and subject != msg.subject:
        msg.subject, edited = subject, True
    if body is not None and body != msg.body:
        msg.body, edited = body, True
    msg.status, msg.error = "approved", ""
    _close_approval(db, "message", msg.id, "approved")
    audit.log(db, "owner", "message.approved", "message", msg.id, edited=edited)
    return deliver(db, msg)


def reject(db: Session, msg: Message) -> None:
    msg.status = "cancelled"
    _close_approval(db, "message", msg.id, "rejected")
    audit.log(db, "owner", "message.rejected", "message", msg.id)


def send_approved_backlog(db: Session) -> int:
    """Retry approved messages held back by the daily cap or a missing Gmail connection."""
    if not gmail.connected(db):
        return 0
    sent = 0
    for m in db.query(Message).filter(Message.status == "approved").order_by(Message.id).limit(50).all():
        if deliver(db, m, actor="system") == "sent":
            sent += 1
    return sent


def create_due_followups(db: Session) -> int:
    """For threads where the prospect hasn't replied, draft the next follow-up for approval."""
    days = list(ss.get(db, "outreach.followup_days") or [])
    made = 0
    for conv in db.query(Conversation).filter(Conversation.status == "waiting").all():
        msgs = conv.messages
        if not msgs or any(m.direction == "in" for m in msgs):
            continue
        sent = [m for m in msgs if m.direction == "out" and m.status == "sent"]
        if not sent or any(m.status in ("needs_review", "approved") for m in msgs):
            continue
        step = max(m.follow_up_step for m in sent)
        if step >= len(days) or not conv.lead or conv.lead.status in ("opted_out", "won", "lost"):
            continue
        first_sent = min(m.sent_at for m in sent if m.sent_at)
        if now() - first_sent < timedelta(days=days[step]):
            continue
        try:
            draft_outreach(db, conv.lead, follow_up_step=step + 1, conversation=conv)
            made += 1
        except OutreachBlocked:
            continue
    if made:
        notify.push(db, f"{made} follow-up{'s' if made > 1 else ''} ready for review",
                    "Prospects who haven't replied are due a follow-up.", "action", "/approvals",
                    dedupe_key=f"followups:{now().date()}")
    return made

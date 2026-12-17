from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Approval, Conversation, Estimate, Lead, Message
from ..security import require_owner
from ..serialize import row
from ..services import audit, conversations, gmail, outreach
from ..services.policy import INTENTS

router = APIRouter(prefix="/api", tags=["messages"], dependencies=[Depends(require_owner)])


def msg_dict(m: Message) -> dict:
    d = row(m)
    d["company"] = m.lead.company if m.lead else ""
    return d


# ------------------------------------------------------------------ approvals

@router.get("/approvals")
def list_approvals(status: str = "pending", db: Session = Depends(get_db)):
    items = db.query(Approval).filter(Approval.status == status).order_by(Approval.id.desc()).limit(200).all()
    out = []
    for a in items:
        d = row(a)
        if a.kind == "message":
            m = db.get(Message, a.ref_id)
            d["message"] = msg_dict(m) if m else None
            if m and m.conversation_id:
                inbound = [x for x in (m.conversation.messages if m.conversation else []) if x.direction == "in"]
                d["inbound"] = row(inbound[-1]) if inbound else None
        elif a.kind == "quote":
            e = db.get(Estimate, a.ref_id)
            d["estimate"] = row(e) if e else None
            d["company"] = e.lead.company if e and e.lead else ""
        out.append(d)
    return out


class ApproveIn(BaseModel):
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=20000)


@router.post("/messages/{mid}/approve")
def approve_message(mid: int, data: ApproveIn, db: Session = Depends(get_db)):
    m = db.get(Message, mid) or _404()
    try:
        status = outreach.approve(db, m, data.subject, data.body)
    except outreach.OutreachBlocked as e:
        raise HTTPException(400, str(e)) from e
    if m.conversation and m.conversation.status == "needs_you" and status == "sent":
        m.conversation.status = "open"
    db.commit()
    return {"status": status, "error": m.error, "message": msg_dict(m)}


class BatchIn(BaseModel):
    ids: list[int] | None = None  # message ids; default: every first email waiting for review


@router.post("/approvals/approve-all")
def approve_all_first_emails(data: BatchIn, db: Session = Depends(get_db)):
    """Approve first emails in one go. Replies to clients still go through one at a time."""
    q = db.query(Message).filter(Message.kind == "outreach", Message.status == "needs_review")
    if data.ids is not None:
        q = q.filter(Message.id.in_(data.ids))
    result = {"sent": 0, "queued": 0, "skipped": 0}
    for m in q.order_by(Message.id).all():
        try:
            status = outreach.approve(db, m)
        except outreach.OutreachBlocked:
            result["skipped"] += 1
            continue
        result["sent" if status == "sent" else "queued"] += 1
    db.commit()
    return result


@router.post("/messages/{mid}/reject")
def reject_message(mid: int, db: Session = Depends(get_db)):
    m = db.get(Message, mid) or _404()
    outreach.reject(db, m)
    if m.conversation and m.conversation.status == "needs_you":
        m.conversation.status = "open"
    db.commit()
    return {"ok": True}


@router.post("/messages/{mid}/mark-sent")
def mark_sent(mid: int, db: Session = Depends(get_db)):
    m = db.get(Message, mid) or _404()
    if m.status != "approved":
        raise HTTPException(400, "Only approved emails can be marked as sent")
    outreach.mark_sent(db, m)
    db.commit()
    return msg_dict(m)


class MessageEdit(BaseModel):
    subject: str = Field(max_length=300)
    body: str = Field(max_length=20000)


@router.put("/messages/{mid}")
def edit_message(mid: int, data: MessageEdit, db: Session = Depends(get_db)):
    m = db.get(Message, mid) or _404()
    if m.status not in ("draft", "needs_review"):
        raise HTTPException(400, "Only drafts can be edited")
    m.subject, m.body = data.subject, data.body
    db.commit()
    return msg_dict(m)


# ------------------------------------------------------------------ outreach log

@router.get("/outreach")
def outreach_log(db: Session = Depends(get_db)):
    msgs = (db.query(Message).filter(Message.direction == "out", Message.kind.in_(["outreach", "followup"]))
            .order_by(Message.id.desc()).limit(300).all())
    return {"messages": [msg_dict(m) for m in msgs], "sent_today": outreach.sent_today(db),
            "gmail_connected": gmail.connected(db)}


# ------------------------------------------------------------------ conversations

@router.get("/conversations")
def list_conversations(db: Session = Depends(get_db)):
    convs = db.query(Conversation).order_by(Conversation.last_message_at.desc()).limit(300).all()
    out = []
    for c in convs:
        last = c.messages[-1] if c.messages else None
        out.append({**row(c), "company": c.lead.company if c.lead else c.counterpart_email,
                    "contact": c.lead.contact_name if c.lead else "",
                    "last_snippet": (last.body[:140] if last else ""), "count": len(c.messages)})
    return out


@router.get("/conversations/{cid}")
def get_conversation(cid: int, db: Session = Depends(get_db)):
    c = db.get(Conversation, cid) or _404()
    db.expire(c)  # messages may have been added in this request via foreign key; reload the list
    return {**row(c), "company": c.lead.company if c.lead else c.counterpart_email,
            "lead": row(c.lead) if c.lead else None,
            "messages": [msg_dict(m) for m in c.messages if m.status != "cancelled"], "intents": INTENTS}


class InboundIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)
    has_attachments: bool = False


@router.post("/conversations/{cid}/inbound")
def log_inbound(cid: int, data: InboundIn, db: Session = Depends(get_db)):
    """Paste a reply you received elsewhere (or test the reply flow without Gmail)."""
    c = db.get(Conversation, cid) or _404()
    conversations.handle_inbound(db, c, body=data.body, has_attachments=data.has_attachments)
    db.commit()
    return get_conversation(cid, db)


class ManualReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=20000)


@router.post("/conversations/{cid}/reply")
def manual_reply(cid: int, data: ManualReplyIn, db: Session = Depends(get_db)):
    """Owner writes a reply directly; it's approved by definition."""
    c = db.get(Conversation, cid) or _404()
    for m in c.messages:
        if m.kind == "reply" and m.status == "needs_review":
            outreach.reject(db, m)
    m = Message(conversation_id=c.id, lead_id=c.lead_id, direction="out", kind="reply", to_email=c.counterpart_email,
                subject=c.subject if c.subject.lower().startswith("re:") else f"Re: {c.subject}", body=data.body,
                status="approved")
    db.add(m)
    db.flush()
    audit.log(db, "owner", "reply.written", "message", m.id)
    status = outreach.deliver(db, m)
    c.status = "open"
    db.commit()
    return {"status": status, "error": m.error, "conversation": get_conversation(cid, db)}


class ConvStatus(BaseModel):
    status: str = Field(pattern="^(open|waiting|needs_you|closed)$")


@router.patch("/conversations/{cid}")
def set_conversation_status(cid: int, data: ConvStatus, db: Session = Depends(get_db)):
    c = db.get(Conversation, cid) or _404()
    c.status = data.status
    db.commit()
    return row(c)


class NewConvIn(BaseModel):
    lead_id: int
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)


@router.post("/conversations")
def start_from_inbound(data: NewConvIn, db: Session = Depends(get_db)):
    """Log an email a lead sent you first (e.g. they found you), so DevPilot can triage it."""
    lead = db.get(Lead, data.lead_id) or _404()
    c = Conversation(lead_id=lead.id, subject=data.subject, counterpart_email=lead.email, status="open")
    db.add(c)
    db.flush()
    conversations.handle_inbound(db, c, body=data.body, subject=data.subject)
    db.commit()
    return get_conversation(c.id, db)


@router.post("/sync")
def sync_now(db: Session = Depends(get_db)):
    if not gmail.connected(db):
        raise HTTPException(400, "Connect Gmail in Settings first")
    try:
        n = conversations.sync_gmail(db)
        sent = outreach.send_approved_backlog(db)
    except gmail.GmailError as e:
        db.commit()
        raise HTTPException(502, str(e)) from e
    db.commit()
    return {"new_replies": n, "sent": sent}


def _404():
    raise HTTPException(404, "Not found")

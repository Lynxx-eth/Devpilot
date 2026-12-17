"""Database tables. One owner, so there is no user_id on anything."""
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text, event, inspect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _fit_strings(_mapper, _conn, target) -> None:
    """PostgreSQL rejects text longer than a VARCHAR column (SQLite silently allows it). Email subjects, website
    titles and CSV cells come from outside, so trim them to the column size instead of failing the save."""
    for attr in inspect(target).mapper.column_attrs:
        col_type = attr.columns[0].type
        limit = getattr(col_type, "length", None)
        if isinstance(col_type, String) and limit:
            value = getattr(target, attr.key, None)
            if isinstance(value, str) and len(value) > limit:
                setattr(target, attr.key, value[:limit])


event.listen(Base, "before_insert", _fit_strings, propagate=True)
event.listen(Base, "before_update", _fit_strings, propagate=True)


class Stamped:
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


# ---------------------------------------------------------------- owner & settings

class OwnerProfile(Base):
    __tablename__ = "owner_profile"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str] = mapped_column(String(200), default="")
    headline: Mapped[str] = mapped_column(String(200), default="")
    bio: Mapped[str] = mapped_column(Text, default="")
    skills: Mapped[list[str]] = mapped_column(JSON, default=list)
    writing_style: Mapped[str] = mapped_column(Text, default="Friendly, direct and specific. Short paragraphs. No hype.")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    hourly_rate: Mapped[float] = mapped_column(Float, default=50.0)
    weekly_capacity_hours: Mapped[int] = mapped_column(Integer, default=30)
    availability: Mapped[str] = mapped_column(String(200), default="Available for new projects")
    password_hash: Mapped[str] = mapped_column(String(255), default="")
    totp_secret: Mapped[str] = mapped_column(String(255), default="")  # encrypted
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Setting(Base):
    """Key/value settings. Secret values are stored encrypted (see services.crypto)."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[Any] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Service(Stamped, Base):
    __tablename__ = "services"
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    price_from: Mapped[float] = mapped_column(Float, default=0)
    price_to: Mapped[float] = mapped_column(Float, default=0)
    typical_hours: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class PortfolioEntry(Stamped, Base):
    __tablename__ = "portfolio_entries"
    title: Mapped[str] = mapped_column(String(160))
    summary: Mapped[str] = mapped_column(Text, default="")
    contribution: Mapped[str] = mapped_column(Text, default="")  # what the owner personally did
    technologies: Mapped[list[str]] = mapped_column(JSON, default=list)
    industry: Mapped[str] = mapped_column(String(80), default="")
    url: Mapped[str] = mapped_column(String(400), default="")
    image_url: Mapped[str] = mapped_column(String(400), default="")
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # only verified entries are used in outreach


# ---------------------------------------------------------------- leads

class Lead(Stamped, Base):
    __tablename__ = "leads"
    company: Mapped[str] = mapped_column(String(200))
    contact_name: Mapped[str] = mapped_column(String(160), default="")
    email: Mapped[str] = mapped_column(String(200), default="", index=True)
    website: Mapped[str] = mapped_column(String(400), default="")
    domain: Mapped[str] = mapped_column(String(200), default="", index=True)
    country: Mapped[str] = mapped_column(String(80), default="")
    industry: Mapped[str] = mapped_column(String(120), default="")
    kind: Mapped[str] = mapped_column(String(20), default="client")  # client | agency
    source: Mapped[str] = mapped_column(String(40), default="manual")  # manual | csv | url
    source_detail: Mapped[str] = mapped_column(String(400), default="")
    # Public social links found on their site or in the source: {"x": url, "telegram": url, "discord": url}
    socials: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    # Local businesses (from maps): how to reach them without a website.
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True, default="")
    address: Mapped[str | None] = mapped_column(String(300), nullable=True, default="")
    maps_url: Mapped[str | None] = mapped_column(String(400), nullable=True, default="")
    # {"provider": "google"|"osm", "category": str, "rating": float, "reviews": int}
    place: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    # Job posts and tokens: {"type": "job", "title", "apply_url", "board", ...} or {"type": "token", "chain", ...}
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="new", index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    score_reasons: Mapped[list[dict]] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)

    analyses: Mapped[list["LeadAnalysis"]] = relationship(back_populates="lead", cascade="all, delete-orphan",
                                                          order_by="LeadAnalysis.id.desc()")


LEAD_STATUSES = ["new", "researched", "qualified", "contacted", "replied", "won", "lost", "opted_out"]


class LeadAnalysis(Stamped, Base):
    __tablename__ = "lead_analyses"
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id", ondelete="CASCADE"), index=True)
    url: Mapped[str] = mapped_column(String(400))
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    signals: Mapped[dict] = mapped_column(JSON, default=dict)
    opportunities: Mapped[list[str]] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")

    lead: Mapped[Lead] = relationship(back_populates="analyses")


# ---------------------------------------------------------------- messages

class Conversation(Stamped, Base):
    __tablename__ = "conversations"
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), index=True, nullable=True)
    subject: Mapped[str] = mapped_column(String(300), default="")
    counterpart_email: Mapped[str] = mapped_column(String(200), default="", index=True)
    gmail_thread_id: Mapped[str] = mapped_column(String(120), default="", index=True)
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | waiting | needs_you | closed
    last_message_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", order_by="Message.id")
    lead: Mapped[Lead | None] = relationship()


class Message(Stamped, Base):
    __tablename__ = "messages"
    conversation_id: Mapped[int | None] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"),
                                                        index=True, nullable=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), index=True, nullable=True)
    direction: Mapped[str] = mapped_column(String(4), default="out")  # out | in
    kind: Mapped[str] = mapped_column(String(20), default="outreach")  # outreach | followup | reply | inbound
    to_email: Mapped[str] = mapped_column(String(200), default="")
    from_email: Mapped[str] = mapped_column(String(200), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    # draft | needs_review | approved | scheduled | sent | failed | received | cancelled
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    ai_generated: Mapped[bool] = mapped_column(Boolean, default=False)
    ai_provider: Mapped[str] = mapped_column(String(40), default="")
    intent: Mapped[str] = mapped_column(String(40), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0)
    policy: Mapped[dict] = mapped_column(JSON, default=dict)  # safety-gate result
    gmail_message_id: Mapped[str] = mapped_column(String(120), default="", index=True)
    rfc_message_id: Mapped[str] = mapped_column(String(300), default="")
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    follow_up_step: Mapped[int] = mapped_column(Integer, default=0)

    conversation: Mapped[Conversation | None] = relationship(back_populates="messages")
    lead: Mapped[Lead | None] = relationship()


class Suppression(Stamped, Base):
    __tablename__ = "suppressions"
    email: Mapped[str] = mapped_column(String(200), unique=True)
    reason: Mapped[str] = mapped_column(String(120), default="opt-out")


# ---------------------------------------------------------------- approvals & audit

class Approval(Stamped, Base):
    __tablename__ = "approvals"
    kind: Mapped[str] = mapped_column(String(20))  # message | quote
    ref_id: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(300))
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending | approved | rejected
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AuditLog(Stamped, Base):
    __tablename__ = "audit_logs"
    actor: Mapped[str] = mapped_column(String(20))  # owner | system | ai
    action: Mapped[str] = mapped_column(String(80))
    entity: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


# ---------------------------------------------------------------- pricing & delivery

class Estimate(Stamped, Base):
    __tablename__ = "estimates"
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    brief: Mapped[str] = mapped_column(Text, default="")
    items: Mapped[list[dict]] = mapped_column(JSON, default=list)  # {name, hours, note}
    hourly_rate: Mapped[float] = mapped_column(Float, default=0)
    expenses: Mapped[float] = mapped_column(Float, default=0)
    risk: Mapped[str] = mapped_column(String(10), default="medium")  # low | medium | high
    contingency_pct: Mapped[float] = mapped_column(Float, default=15)
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    rationale: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | approved | sent | accepted | declined
    approved_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    approved_weeks: Mapped[int | None] = mapped_column(Integer, nullable=True)

    lead: Mapped[Lead | None] = relationship()


class Project(Stamped, Base):
    __tablename__ = "projects"
    name: Mapped[str] = mapped_column(String(200))
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    estimate_id: Mapped[int | None] = mapped_column(ForeignKey("estimates.id", ondelete="SET NULL"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="planning")  # planning | active | review | done | paused
    budget: Mapped[float] = mapped_column(Float, default=0)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")

    tasks: Mapped[list["Task"]] = relationship(back_populates="project", cascade="all, delete-orphan",
                                               order_by="Task.position")
    lead: Mapped[Lead | None] = relationship()


class Task(Stamped, Base):
    __tablename__ = "tasks"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    phase: Mapped[str] = mapped_column(String(20), default="build")  # requirements | build | quality
    title: Mapped[str] = mapped_column(String(300))
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    milestone: Mapped[str] = mapped_column(String(120), default="")
    position: Mapped[int] = mapped_column(Integer, default=0)

    project: Mapped[Project] = relationship(back_populates="tasks")


class ChangeRequest(Stamped, Base):
    """Extra work asked for after a project starts. Only the owner's approval changes budget or deadline."""
    __tablename__ = "change_requests"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    hours: Mapped[float] = mapped_column(Float, default=0)
    price: Mapped[float] = mapped_column(Float, default=0)
    extra_days: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed | approved | rejected
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Invoice(Stamped, Base):
    __tablename__ = "invoices"
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    number: Mapped[str] = mapped_column(String(40))
    amount: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(10), default="draft")  # draft | sent | paid
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")


class Expense(Stamped, Base):
    __tablename__ = "expenses"
    spent_on: Mapped[date] = mapped_column(Date)
    category: Mapped[str] = mapped_column(String(60), default="other")
    amount: Mapped[float] = mapped_column(Float)
    note: Mapped[str] = mapped_column(String(300), default="")
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)


class Notification(Stamped, Base):
    __tablename__ = "notifications"
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    level: Mapped[str] = mapped_column(String(10), default="info")  # info | action | success | warning
    link: Mapped[str] = mapped_column(String(200), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    dedupe_key: Mapped[str] = mapped_column(String(160), default="", index=True)
    deliveries: Mapped[dict] = mapped_column(JSON, default=dict)  # {telegram: "sent"|"failed: ..", email: ...}


class AIUsage(Stamped, Base):
    __tablename__ = "ai_usage"
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(80))
    task: Mapped[str] = mapped_column(String(60))
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=True)

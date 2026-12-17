from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (Approval, ChangeRequest, Estimate, Expense, Invoice, Lead, OwnerProfile, Project, Task,
                      now)
from ..security import require_owner
from ..serialize import row
from ..services import ai, audit, notify, pricing

router = APIRouter(prefix="/api", tags=["delivery"], dependencies=[Depends(require_owner)])


# ------------------------------------------------------------------ estimates

class Item(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    hours: float = Field(ge=0, le=1000)
    note: str = Field(default="", max_length=300)


class EstimateIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    lead_id: int | None = None
    brief: str = Field(default="", max_length=20000)
    use_ai: bool = True


class EstimatePatch(BaseModel):
    title: str | None = None
    items: list[Item] | None = None
    hourly_rate: float | None = Field(default=None, ge=0)
    expenses: float | None = Field(default=None, ge=0)
    risk: str | None = Field(default=None, pattern="^(low|medium|high)$")
    contingency_pct: float | None = Field(default=None, ge=0, le=100)


def _owner(db: Session) -> OwnerProfile:
    return db.query(OwnerProfile).first()


def est_dict(e: Estimate) -> dict:
    return {**row(e), "company": e.lead.company if e.lead else ""}


def _recompute(db: Session, e: Estimate) -> None:
    e.breakdown = pricing.compute(e.items, e.hourly_rate, e.expenses, e.risk, e.contingency_pct,
                                  _owner(db).weekly_capacity_hours)


@router.get("/estimates")
def list_estimates(db: Session = Depends(get_db)):
    return [est_dict(e) for e in db.query(Estimate).order_by(Estimate.id.desc()).limit(200).all()]


@router.post("/estimates")
def create_estimate(data: EstimateIn, db: Session = Depends(get_db)):
    if data.lead_id and not db.get(Lead, data.lead_id):
        raise HTTPException(404, "Lead not found")
    rationale, provider = "", ""
    items = None
    if data.use_ai and data.brief.strip():
        try:
            items, provider, risks = pricing.items_from_ai(db, data.brief)
            rationale = ("Line items drafted by " + provider + " from the brief. Check every line." +
                         (" Risks it noticed: " + "; ".join(risks) if risks else ""))
        except ai.AIUnavailable as e:
            rationale = f"AI not used ({e}). Line items matched from keywords in the brief."
    if items is None:
        items = pricing.items_from_rules(data.brief)
        rationale = rationale or "Line items matched from keywords in the brief. Adjust the hours to your experience."
    o = _owner(db)
    # Column defaults only apply on INSERT, and we compute before that, so set them explicitly.
    e = Estimate(title=data.title, lead_id=data.lead_id, brief=data.brief, items=items, hourly_rate=o.hourly_rate,
                 expenses=0.0, risk="medium", contingency_pct=15.0, rationale=rationale)
    _recompute(db, e)
    db.add(e)
    db.flush()
    db.add(Approval(kind="quote", ref_id=e.id, title=f"Quote: {e.title}",
                    reason="Prices are always your decision. Review the hours and pick a price."))
    audit.log(db, "ai" if provider else "system", "estimate.created", "estimate", e.id)
    db.commit()
    return est_dict(e)


@router.get("/estimates/{eid}")
def get_estimate(eid: int, db: Session = Depends(get_db)):
    return est_dict(db.get(Estimate, eid) or _404())


@router.patch("/estimates/{eid}")
def update_estimate(eid: int, data: EstimatePatch, db: Session = Depends(get_db)):
    e = db.get(Estimate, eid) or _404()
    if e.status not in ("draft",):
        raise HTTPException(400, "Approved quotes are locked. Duplicate it to change the numbers")
    d = data.model_dump(exclude_none=True)
    if "items" in d:
        d["items"] = [dict(i) for i in d["items"]]
    for k, v in d.items():
        setattr(e, k, v)
    _recompute(db, e)
    db.commit()
    return est_dict(e)


class ApproveQuote(BaseModel):
    price: float = Field(gt=0)
    weeks: int = Field(ge=1, le=104)


@router.post("/estimates/{eid}/approve")
def approve_estimate(eid: int, data: ApproveQuote, db: Session = Depends(get_db)):
    e = db.get(Estimate, eid) or _404()
    if e.status != "draft":
        raise HTTPException(400, f"This quote is already {e.status}")
    e.status, e.approved_price, e.approved_weeks = "approved", data.price, data.weeks
    for a in db.query(Approval).filter(Approval.kind == "quote", Approval.ref_id == eid, Approval.status == "pending"):
        a.status, a.decided_at = "approved", now()
    audit.log(db, "owner", "estimate.approved", "estimate", eid, price=data.price, weeks=data.weeks)
    db.commit()
    return est_dict(e)


class QuoteStatus(BaseModel):
    status: str = Field(pattern="^(sent|accepted|declined)$")


@router.post("/estimates/{eid}/status")
def estimate_status(eid: int, data: QuoteStatus, db: Session = Depends(get_db)):
    e = db.get(Estimate, eid) or _404()
    if e.status == "draft":
        raise HTTPException(400, "Approve a price first")
    e.status = data.status
    audit.log(db, "owner", f"estimate.{data.status}", "estimate", eid)
    project = None
    if data.status == "accepted":
        if e.lead:
            e.lead.status = "won"
        project = db.query(Project).filter(Project.estimate_id == eid).first() or _project_from_estimate(db, e)
        notify.push(db, f"Quote accepted: {e.title}", f"Project workspace created ({e.approved_weeks} weeks).",
                    "success", f"/projects?p={project.id}")
    elif data.status == "declined" and e.lead and e.lead.status not in ("won",):
        e.lead.status = "lost"
    db.commit()
    return {"estimate": est_dict(e), "project_id": project.id if project else None}


@router.post("/estimates/{eid}/duplicate")
def duplicate_estimate(eid: int, db: Session = Depends(get_db)):
    e = db.get(Estimate, eid) or _404()
    c = Estimate(title=e.title + " (copy)", lead_id=e.lead_id, brief=e.brief, items=list(e.items),
                 hourly_rate=e.hourly_rate, expenses=e.expenses, risk=e.risk, contingency_pct=e.contingency_pct,
                 rationale=e.rationale)
    _recompute(db, c)
    db.add(c)
    db.flush()
    db.add(Approval(kind="quote", ref_id=c.id, title=f"Quote: {c.title}", reason="Prices are always your decision."))
    db.commit()
    return est_dict(c)


@router.delete("/estimates/{eid}")
def delete_estimate(eid: int, db: Session = Depends(get_db)):
    e = db.get(Estimate, eid) or _404()
    for a in db.query(Approval).filter(Approval.kind == "quote", Approval.ref_id == eid):
        db.delete(a)
    db.delete(e)
    db.commit()
    return {"ok": True}


QUALITY_TASKS = ["Security review", "Acceptance tests with the client", "Performance check", "Deploy to production",
                 "Handover notes and walkthrough"]


def _project_from_estimate(db: Session, e: Estimate) -> Project:
    start = date.today()
    p = Project(name=e.title, lead_id=e.lead_id, estimate_id=e.id, status="active", budget=e.approved_price or 0,
                start_date=start, due_date=start + timedelta(weeks=e.approved_weeks or 1))
    db.add(p)
    db.flush()
    pos = 0
    skip = {"testing and qa", "deployment and handover", "project management", "discovery and requirements"}
    db.add(Task(project_id=p.id, phase="requirements", title="Kick-off call and confirm written scope",
                milestone="Scope signed off", position=pos))
    for it in e.items:
        if it["name"].lower() in skip:
            continue
        pos += 1
        db.add(Task(project_id=p.id, phase="requirements", title=f"Confirm details: {it['name']}", position=pos))
        pos += 1
        db.add(Task(project_id=p.id, phase="build", title=it["name"], milestone="Build complete", position=pos))
    for t in QUALITY_TASKS:
        pos += 1
        db.add(Task(project_id=p.id, phase="quality", title=t, milestone="Launch", position=pos))
    audit.log(db, "system", "project.created", "project", p.id, from_estimate=e.id)
    return p


# ------------------------------------------------------------------ projects & tasks

def project_dict(p: Project, tasks: bool = False) -> dict:
    total = len(p.tasks)
    done = sum(1 for t in p.tasks if t.done)
    d = {**row(p), "company": p.lead.company if p.lead else "", "tasks_total": total, "tasks_done": done}
    if tasks:
        d["tasks"] = [row(t) for t in p.tasks]
    return d


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    lead_id: int | None = None
    budget: float = Field(default=0, ge=0)
    start_date: date | None = None
    due_date: date | None = None
    notes: str = Field(default="", max_length=5000)


class ProjectPatch(BaseModel):
    name: str | None = None
    status: str | None = Field(default=None, pattern="^(planning|active|review|done|paused)$")
    budget: float | None = Field(default=None, ge=0)
    start_date: date | None = None
    due_date: date | None = None
    notes: str | None = None


@router.get("/projects")
def list_projects(db: Session = Depends(get_db)):
    return [project_dict(p) for p in db.query(Project).order_by(Project.id.desc()).all()]


@router.post("/projects")
def create_project(data: ProjectIn, db: Session = Depends(get_db)):
    p = Project(**data.model_dump(), status="planning")
    db.add(p)
    db.flush()
    for i, t in enumerate(["Kick-off call and confirm written scope"]):
        db.add(Task(project_id=p.id, phase="requirements", title=t, position=i))
    for i, t in enumerate(QUALITY_TASKS):
        db.add(Task(project_id=p.id, phase="quality", title=t, position=100 + i))
    audit.log(db, "owner", "project.created", "project", p.id)
    db.commit()
    db.refresh(p)
    return project_dict(p, True)


@router.get("/projects/{pid}")
def get_project(pid: int, db: Session = Depends(get_db)):
    p = db.get(Project, pid) or _404()
    d = project_dict(p, True)
    d["invoices"] = [row(i) for i in db.query(Invoice).filter(Invoice.project_id == pid).order_by(Invoice.id).all()]
    d["changes"] = [row(c) for c in db.query(ChangeRequest).filter(ChangeRequest.project_id == pid)
                    .order_by(ChangeRequest.id.desc()).all()]
    return d


@router.patch("/projects/{pid}")
def update_project(pid: int, data: ProjectPatch, db: Session = Depends(get_db)):
    p = db.get(Project, pid) or _404()
    d = data.model_dump(exclude_unset=True)
    for k, v in d.items():
        if v is not None or k in ("start_date", "due_date"):
            setattr(p, k, v)
    db.commit()
    return get_project(pid, db)


@router.delete("/projects/{pid}")
def delete_project(pid: int, db: Session = Depends(get_db)):
    p = db.get(Project, pid) or _404()
    db.delete(p)
    db.commit()
    return {"ok": True}


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    phase: str = Field(default="build", pattern="^(requirements|build|quality)$")
    milestone: str = Field(default="", max_length=120)


class TaskPatch(BaseModel):
    title: str | None = None
    phase: str | None = Field(default=None, pattern="^(requirements|build|quality)$")
    done: bool | None = None
    milestone: str | None = None


@router.post("/projects/{pid}/tasks")
def add_task(pid: int, data: TaskIn, db: Session = Depends(get_db)):
    p = db.get(Project, pid) or _404()
    pos = max([t.position for t in p.tasks] or [0]) + 1
    t = Task(project_id=pid, position=pos, **data.model_dump())
    db.add(t)
    db.commit()
    return row(t)


@router.patch("/tasks/{tid}")
def update_task(tid: int, data: TaskPatch, db: Session = Depends(get_db)):
    t = db.get(Task, tid) or _404()
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(t, k, v)
    p = t.project
    if p.tasks and all(x.done for x in p.tasks) and p.status in ("active", "planning"):
        p.status = "review"
        notify.push(db, f"All tasks done: {p.name}", "Ready for final review and handover.", "success",
                    f"/projects?p={p.id}", dedupe_key=f"alldone:{p.id}")
    db.commit()
    return row(t)


@router.delete("/tasks/{tid}")
def delete_task(tid: int, db: Session = Depends(get_db)):
    t = db.get(Task, tid) or _404()
    db.delete(t)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ change requests

class ChangeIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    hours: float | None = Field(default=None, ge=0, le=2000)
    extra_days: int = Field(default=0, ge=0, le=365)


class ChangeDecision(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    price: float | None = Field(default=None, ge=0)
    extra_days: int | None = Field(default=None, ge=0, le=365)


@router.get("/projects/{pid}/changes")
def list_changes(pid: int, db: Session = Depends(get_db)):
    db.get(Project, pid) or _404()
    rows = db.query(ChangeRequest).filter(ChangeRequest.project_id == pid).order_by(ChangeRequest.id.desc()).all()
    return [row(c) for c in rows]


@router.post("/projects/{pid}/changes")
def add_change(pid: int, data: ChangeIn, db: Session = Depends(get_db)):
    """Record a requested change. Hours default to the pricing rules; the price is only a suggestion."""
    p = db.get(Project, pid) or _404()
    hours = data.hours
    if hours is None:
        hours = pricing.change_hours(f"{data.title}\n{data.description}")
    rate = _owner(db).hourly_rate
    c = ChangeRequest(project_id=p.id, title=data.title, description=data.description, hours=round(hours, 1),
                      price=round(hours * rate, 2), extra_days=data.extra_days, status="proposed")
    db.add(c)
    db.flush()
    audit.log(db, "owner", "change.proposed", "project", p.id, change=c.id, hours=c.hours)
    notify.push(db, f"Change request on {p.name}", f"{c.title}: needs your decision on price and timing.",
                "action", f"/projects?p={p.id}", dedupe_key=f"change:{c.id}")
    db.commit()
    return row(c)


@router.post("/changes/{cid}/decide")
def decide_change(cid: int, data: ChangeDecision, db: Session = Depends(get_db)):
    c = db.get(ChangeRequest, cid) or _404()
    if c.status != "proposed":
        raise HTTPException(409, "This change request was already decided")
    p = db.get(Project, c.project_id)
    if data.decision == "approve":
        if data.price is not None:
            c.price = data.price
        if data.extra_days is not None:
            c.extra_days = data.extra_days
        c.status = "approved"
        p.budget = round((p.budget or 0) + c.price, 2)
        if p.due_date and c.extra_days:
            p.due_date = p.due_date + timedelta(days=c.extra_days)
        pos = max([t.position for t in p.tasks] or [0]) + 1
        db.add(Task(project_id=p.id, phase="build", title=f"Change: {c.title}", milestone="Change request",
                    position=pos))
    else:
        c.status = "rejected"
    c.decided_at = now()
    audit.log(db, "owner", f"change.{c.status}", "project", p.id, change=c.id, price=c.price,
              extra_days=c.extra_days)
    db.commit()
    return row(c)


# ------------------------------------------------------------------ money

class InvoiceIn(BaseModel):
    project_id: int | None = None
    amount: float = Field(gt=0)
    status: str = Field(default="draft", pattern="^(draft|sent|paid)$")
    issued_on: date | None = None
    paid_on: date | None = None
    note: str = Field(default="", max_length=300)


class ExpenseIn(BaseModel):
    spent_on: date
    category: str = Field(default="other", max_length=60)
    amount: float = Field(gt=0)
    note: str = Field(default="", max_length=300)
    project_id: int | None = None


@router.get("/invoices")
def list_invoices(db: Session = Depends(get_db)):
    out = []
    for i in db.query(Invoice).order_by(Invoice.id.desc()).all():
        p = db.get(Project, i.project_id) if i.project_id else None
        out.append({**row(i), "project": p.name if p else ""})
    return out


@router.post("/invoices")
def create_invoice(data: InvoiceIn, db: Session = Depends(get_db)):
    n = db.query(Invoice).count() + 1
    d = data.model_dump()
    if d["status"] == "paid" and not d["paid_on"]:
        d["paid_on"] = date.today()
    inv = Invoice(number=f"INV-{date.today().year}-{n:03d}", **d)
    db.add(inv)
    db.flush()
    audit.log(db, "owner", "invoice.created", "invoice", inv.id, amount=inv.amount)
    db.commit()
    return row(inv)


@router.put("/invoices/{iid}")
def update_invoice(iid: int, data: InvoiceIn, db: Session = Depends(get_db)):
    inv = db.get(Invoice, iid) or _404()
    d = data.model_dump()
    if d["status"] == "paid" and not d["paid_on"]:
        d["paid_on"] = inv.paid_on or date.today()
    for k, v in d.items():
        setattr(inv, k, v)
    if d["status"] == "paid":
        notify.push(db, f"Payment received: {inv.number}", f"{inv.amount:,.2f} marked as paid.", "success",
                    "/money", dedupe_key=f"paid:{inv.id}", channels=False)
    db.commit()
    return row(inv)


@router.delete("/invoices/{iid}")
def delete_invoice(iid: int, db: Session = Depends(get_db)):
    db.delete(db.get(Invoice, iid) or _404())
    db.commit()
    return {"ok": True}


@router.get("/expenses")
def list_expenses(db: Session = Depends(get_db)):
    return [row(e) for e in db.query(Expense).order_by(Expense.spent_on.desc(), Expense.id.desc()).all()]


@router.post("/expenses")
def create_expense(data: ExpenseIn, db: Session = Depends(get_db)):
    e = Expense(**data.model_dump())
    db.add(e)
    db.commit()
    return row(e)


@router.delete("/expenses/{xid}")
def delete_expense(xid: int, db: Session = Depends(get_db)):
    db.delete(db.get(Expense, xid) or _404())
    db.commit()
    return {"ok": True}


def _404():
    raise HTTPException(404, "Not found")

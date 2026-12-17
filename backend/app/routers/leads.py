import csv
import io

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import LEAD_STATUSES, Lead, LeadAnalysis, Message, PortfolioEntry
from ..security import require_owner
from ..serialize import row
from ..services import ai, audit, notify, outreach, research, scoring

router = APIRouter(prefix="/api/leads", tags=["leads"], dependencies=[Depends(require_owner)])


class LeadIn(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    contact_name: str = Field(default="", max_length=160)
    email: str = Field(default="", max_length=200)
    website: str = Field(default="", max_length=400)
    country: str = Field(default="", max_length=80)
    industry: str = Field(default="", max_length=120)
    kind: str = Field(default="client", pattern="^(client|agency)$")
    notes: str = Field(default="", max_length=5000)
    source: str = Field(default="manual", max_length=40)
    source_detail: str = Field(default="", max_length=400)


class LeadPatch(BaseModel):
    company: str | None = None
    contact_name: str | None = None
    email: str | None = None
    website: str | None = None
    country: str | None = None
    industry: str | None = None
    kind: str | None = Field(default=None, pattern="^(client|agency)$")
    notes: str | None = None
    status: str | None = None


def lead_dict(lead: Lead, full: bool = False) -> dict:
    d = row(lead)
    latest = lead.analyses[0] if lead.analyses else None
    d["researched_at"] = row(latest)["created_at"] if latest else None
    if full:
        d["analysis"] = row(latest) if latest else None
    return d


def find_duplicate(db: Session, email: str, domain: str, exclude_id: int | None = None) -> Lead | None:
    conds = []
    if email:
        conds.append(Lead.email == email)
    if domain:
        conds.append(Lead.domain == domain)
    if not conds:
        return None
    q = db.query(Lead).filter(or_(*conds))
    if exclude_id:
        q = q.filter(Lead.id != exclude_id)
    return q.first()


def _clean(data: dict) -> dict:
    data = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}
    if data.get("email"):
        data["email"] = data["email"].lower()
    if data.get("website"):
        data["website"] = research.normalize_url(data["website"])
    return data


@router.get("")
def list_leads(status: str = "", q: str = "", db: Session = Depends(get_db)):
    query = db.query(Lead)
    if status:
        query = query.filter(Lead.status == status)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Lead.company.ilike(like), Lead.contact_name.ilike(like), Lead.email.ilike(like),
                                 Lead.industry.ilike(like), Lead.country.ilike(like)))
    leads = query.order_by(Lead.score.desc(), Lead.id.desc()).limit(500).all()
    counts = {s: db.query(Lead).filter(Lead.status == s).count() for s in LEAD_STATUSES}
    return {"leads": [lead_dict(lead) for lead in leads], "counts": counts}


@router.post("")
def create_lead(data: LeadIn, db: Session = Depends(get_db)):
    d = _clean(data.model_dump())
    domain = research.domain_of(d["website"]) if d["website"] else ""
    dup = find_duplicate(db, d["email"], domain)
    if dup:
        raise HTTPException(409, f"Looks like a duplicate of {dup.company} (same email or website)")
    lead = Lead(**d, domain=domain)
    _rescore(db, lead)
    db.add(lead)
    db.flush()
    audit.log(db, "owner", "lead.added", "lead", lead.id, company=lead.company)
    db.commit()
    return lead_dict(lead)


@router.post("/import")
async def import_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = (await file.read())[:2_000_000].decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(raw))
    aliases = {"company": ["company", "business", "name", "organization", "organisation"],
               "contact_name": ["contact_name", "contact", "person", "full name", "first name"],
               "email": ["email", "e-mail", "email address"], "website": ["website", "url", "site", "domain"],
               "country": ["country", "location"], "industry": ["industry", "sector", "category"],
               "kind": ["kind", "type"], "notes": ["notes", "note", "comments"]}
    added, skipped, errors = 0, [], []
    for i, rec in enumerate(reader, start=2):
        rec = {(k or "").strip().lower(): (v or "").strip() for k, v in rec.items()}
        d = {field: next((rec[a] for a in names if rec.get(a)), "") for field, names in aliases.items()}
        if not d["company"]:
            d["company"] = research.domain_of(d["website"]) or (d["email"].split("@")[-1] if d["email"] else "")
        if not d["company"]:
            errors.append(f"Row {i}: no company, website or email")
            continue
        d["kind"] = "agency" if d["kind"].lower().startswith("agen") else "client"
        d = _clean(d)
        domain = research.domain_of(d["website"]) if d["website"] else ""
        if find_duplicate(db, d["email"], domain):
            skipped.append(d["company"])
            continue
        lead = Lead(**d, domain=domain, source="csv", source_detail=file.filename or "upload.csv")
        _rescore(db, lead)
        db.add(lead)
        db.flush()
        added += 1
        if added >= 1000:
            break
    audit.log(db, "owner", "lead.imported", "lead", None, added=added, skipped=len(skipped))
    db.commit()
    return {"added": added, "skipped": skipped[:50], "skipped_count": len(skipped), "errors": errors[:20]}


@router.get("/{lid}")
def get_lead(lid: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lid) or _404()
    d = lead_dict(lead, full=True)
    d["messages"] = [row(m) for m in db.query(Message).filter(Message.lead_id == lid).order_by(Message.id).all()]
    return d


@router.patch("/{lid}")
def update_lead(lid: int, data: LeadPatch, db: Session = Depends(get_db)):
    lead = db.get(Lead, lid) or _404()
    d = _clean(data.model_dump(exclude_none=True))
    if "status" in d and d["status"] not in LEAD_STATUSES:
        raise HTTPException(400, "Unknown status")
    if d.get("status") == "opted_out" and lead.email:
        outreach.suppress(db, lead.email, "marked opted out by owner")
    if "website" in d:
        d["domain"] = research.domain_of(d["website"]) if d["website"] else ""
    if ("email" in d or "domain" in d):
        dup = find_duplicate(db, d.get("email", lead.email), d.get("domain", lead.domain), exclude_id=lid)
        if dup:
            raise HTTPException(409, f"Another lead ({dup.company}) already has that email or website")
    old_status = lead.status
    for k, v in d.items():
        setattr(lead, k, v)
    _rescore(db, lead)
    audit.log(db, "owner", "lead.updated", "lead", lid, fields=list(d))
    if d.get("status") == "won" and old_status != "won":
        notify.push(db, f"{lead.company} is won", "Create an estimate or project to start delivery.", "success",
                    f"/leads?l={lid}")
    db.commit()
    return lead_dict(lead)


@router.delete("/{lid}")
def delete_lead(lid: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lid) or _404()
    audit.log(db, "owner", "lead.deleted", "lead", lid, company=lead.company)
    db.delete(lead)
    db.commit()
    return {"ok": True}


def _rescore(db: Session, lead: Lead) -> None:
    industries = {i.lower() for (i,) in db.query(PortfolioEntry.industry)
                  .filter(PortfolioEntry.verified.is_(True), PortfolioEntry.industry != "").all()}
    latest = lead.analyses[0] if lead.analyses else None
    lead.score, lead.score_reasons = scoring.score_lead(lead, latest, industries)


@router.post("/{lid}/research")
def research_lead(lid: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lid) or _404()
    if not lead.website:
        raise HTTPException(400, "Add the company's website first")
    try:
        final_url, html, size, secs, https_ok = research.fetch(lead.website)
        result = research.analyze_html(html, final_url, size, secs, https_ok)
    except research.FetchError as e:
        analysis = LeadAnalysis(lead_id=lead.id, url=lead.website, error=str(e))
        db.add(analysis)
        db.flush()
        db.refresh(lead)
        _rescore(db, lead)
        db.commit()
        raise HTTPException(422, f"Couldn't analyze the website: {e}") from e

    previous = lead.analyses[0] if lead.analyses else None
    summary = ""
    if previous and previous.content_hash == result["content_hash"] and previous.summary:
        summary = previous.summary  # unchanged page: reuse, don't pay for AI again
    analysis = LeadAnalysis(lead_id=lead.id, url=final_url, content_hash=result["content_hash"], title=result["title"],
                            description=result["description"], signals=result["signals"],
                            opportunities=result["opportunities"], summary=summary)
    db.add(analysis)
    if not lead.email and result["signals"]["emails"]:
        lead.email = result["signals"]["emails"][0]
    db.flush()
    db.refresh(lead)
    _rescore(db, lead)
    if lead.status == "new":
        lead.status = "qualified" if lead.score >= scoring.QUALIFIED_AT else "researched"
    # Spend AI only on leads worth contacting.
    if not summary and lead.score >= scoring.QUALIFIED_AT and ai.active_provider(db) != "none":
        try:
            text, _ = ai.complete(db, "lead_summary",
                                  "Summarize this business for a freelance developer in 2-3 sentences: what they do, "
                                  "who their customers are, and one way better software could help them.",
                                  ai.untrusted("website", result["text"], 6000))
            analysis.summary = text.strip()[:1500]
        except ai.AIUnavailable:
            pass
    audit.log(db, "system", "lead.researched", "lead", lid, score=lead.score)
    db.commit()
    return get_lead(lid, db)


@router.post("/{lid}/draft")
def draft_for_lead(lid: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lid) or _404()
    existing = (db.query(Message).filter(Message.lead_id == lid, Message.kind == "outreach",
                                         Message.status.in_(["needs_review", "approved", "sent"])).first())
    if existing:
        raise HTTPException(409, "There's already a first email for this lead. Check Outreach")
    try:
        msg = outreach.draft_outreach(db, lead)
    except outreach.OutreachBlocked as e:
        raise HTTPException(400, str(e)) from e
    db.commit()
    return row(msg)


def _404():
    raise HTTPException(404, "Lead not found")

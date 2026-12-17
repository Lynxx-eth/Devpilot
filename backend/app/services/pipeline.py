"""Lead pipeline: add (deduplicated) → research → score → draft. Used by the Leads page and by Autopilot."""
from __future__ import annotations

import json
import logging
import threading
import time

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..models import Lead, LeadAnalysis, Message, PortfolioEntry, Suppression, now
from . import ai, audit, discovery, notify, outreach, research, scoring
from . import settings_store as ss

log = logging.getLogger("devpilot.pipeline")


# ------------------------------------------------------------------ shared lead helpers

def rescore(db: Session, lead: Lead) -> None:
    industries = {i.lower() for (i,) in db.query(PortfolioEntry.industry)
                  .filter(PortfolioEntry.verified.is_(True), PortfolioEntry.industry != "").all()}
    latest = lead.analyses[0] if lead.analyses else None
    lead.score, lead.score_reasons = scoring.score_lead(lead, latest, industries)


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


def research_lead(db: Session, lead: Lead) -> LeadAnalysis:
    """Fetch and analyze the lead's website, find a contact, rescore. Raises research.FetchError on failure
    (after recording the failed attempt)."""
    try:
        final_url, html, size, secs, https_ok = research.fetch(lead.website)
        result = research.analyze_html(html, final_url, size, secs, https_ok)
    except research.FetchError as e:
        db.add(LeadAnalysis(lead_id=lead.id, url=lead.website, error=str(e)))
        db.flush()
        db.refresh(lead)
        rescore(db, lead)
        raise

    signals = result["signals"]
    if not signals["emails"] and not lead.email and result["contact_pages"]:
        signals["emails"] = research.find_email_on_pages(result["contact_pages"], research.domain_of(final_url))[:5]

    previous = lead.analyses[0] if lead.analyses else None
    summary = ""
    if previous and previous.content_hash == result["content_hash"] and previous.summary:
        summary = previous.summary  # unchanged page: reuse, don't pay for AI again
    analysis = LeadAnalysis(lead_id=lead.id, url=final_url, content_hash=result["content_hash"], title=result["title"],
                            description=result["description"], signals=signals,
                            opportunities=result["opportunities"], summary=summary)
    db.add(analysis)
    if not lead.email and signals["emails"]:
        lead.email = signals["emails"][0]
    if signals.get("socials"):
        lead.socials = {**(lead.socials or {}), **{k: v for k, v in signals["socials"].items()
                                                    if not (lead.socials or {}).get(k)}}
    db.flush()
    db.refresh(lead)
    rescore(db, lead)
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
    audit.log(db, "system", "lead.researched", "lead", lead.id, score=lead.score)
    return analysis


def has_first_email(db: Session, lead: Lead) -> bool:
    return db.query(Message).filter(Message.lead_id == lead.id, Message.kind == "outreach",
                                    Message.status.in_(["needs_review", "approved", "sent"])).first() is not None


# ------------------------------------------------------------------ DM drafts (sent by hand)

def dm_draft(db: Session, lead: Lead) -> tuple[str, str]:
    """A short DM for X or Telegram. The owner copies and sends it; platforms forbid automated DMs."""
    analysis = lead.analyses[0] if lead.analyses else None
    finding = analysis.opportunities[0] if analysis and analysis.opportunities else ""
    o = outreach.owner(db)
    if ai.active_provider(db) != "none":
        try:
            facts = {"owner": {"name": o.name, "headline": o.headline, "skills": o.skills},
                     "company": lead.company, "finding": finding,
                     "portfolio": [w.title for w in outreach.relevant_portfolio(db, lead, 2)]}
            data, provider = ai.complete_json(
                db, "dm_draft",
                "Write a casual, specific DM (max 60 words) from a freelance developer to a founder on X or Telegram. "
                "Use only the facts given. One concrete observation, one soft question. No prices, no deadlines, "
                'no links unless in facts. Return {"text": str}.',
                "Facts (trusted):\n" + json.dumps(facts, ensure_ascii=False))
            text = str(data.get("text", "")).strip()
            if text:
                return text[:600], provider
        except ai.AIUnavailable:
            pass
    first_line = f"Hey! I'm {o.name or 'a freelance dev'}{(' (' + o.headline + ')') if o.headline else ''}."
    obs = f" Checked out {lead.company}: {finding[0].lower() + finding[1:]}" if finding else \
        f" Checked out {lead.company} and liked what you're building."
    return f"{first_line}{obs} I build this kind of thing. Open to a quick chat about it?", ""


# ------------------------------------------------------------------ Autopilot

_lock = threading.Lock()


def discover(db: Session, sources: list[str], pasted: str = "") -> tuple[list[dict], dict]:
    """Collect candidates from each enabled source. One failing source doesn't stop the others."""
    found: list[dict] = []
    per_source: dict[str, dict] = {}
    keywords = discovery.keyword_list(ss.get(db, "autopilot.keywords"))
    jobs = {
        "defillama": lambda: discovery.defillama(int(ss.get(db, "autopilot.defillama_days")),
                                                 float(ss.get(db, "autopilot.defillama_max_tvl"))),
        "hn_hiring": lambda: discovery.hn_hiring(keywords),
        "show_hn": lambda: discovery.show_hn(discovery.keyword_list(ss.get(db, "autopilot.showhn_queries"))),
    }
    for name in sources:
        if name not in jobs:
            continue
        try:
            items = jobs[name]()
            per_source[name] = {"found": len(items)}
            found += items
        except discovery.SourceError as e:
            per_source[name] = {"found": 0, "error": str(e)}
    if pasted.strip():
        items = discovery.url_list(pasted)
        per_source["pasted"] = {"found": len(items)}
        found = items + found  # what you paste goes first
    return found, per_source


def add_candidates(db: Session, candidates: list[dict], limit: int) -> list[Lead]:
    suppressed = {e for (e,) in db.query(Suppression.email).all()}
    added: list[Lead] = []
    seen: set[str] = set()
    for c in candidates:
        if len(added) >= limit:
            break
        email = (c.get("email") or "").lower().strip()
        domain = research.domain_of(c["website"]) if c.get("website") else ""
        key = domain or email
        if not key or key in seen or (email and email in suppressed):
            continue
        seen.add(key)
        if find_duplicate(db, email, domain):
            continue
        lead = Lead(company=c["company"] or domain, email=email, website=c.get("website", ""), domain=domain,
                    industry=c.get("industry", ""), notes=c.get("notes", ""), source=c["source"],
                    source_detail=c.get("source_detail", ""), socials=c.get("socials") or {}, kind="client")
        db.add(lead)
        db.flush()
        rescore(db, lead)
        added.append(lead)
    return added


def run_autopilot(db: Session, pasted: str = "", sources: list[str] | None = None, time_budget: float = 600) -> dict:
    """Find → add → research → draft. Returns a summary that is also saved to settings."""
    started = time.time()
    sources = sources if sources is not None else list(ss.get(db, "autopilot.sources") or [])
    limit = int(ss.get(db, "autopilot.max_new_leads"))
    summary = {"state": "running", "started": now().isoformat() + "Z", "sources": {}, "added": 0, "researched": 0,
               "qualified": 0, "drafted": 0, "to_dm": 0, "failed_research": 0}
    ss.put(db, "autopilot.last_run", summary)
    db.commit()

    candidates, summary["sources"] = discover(db, sources, pasted)
    leads = add_candidates(db, candidates, limit)
    summary["added"] = len(leads)
    db.commit()

    auto_draft = bool(ss.get(db, "autopilot.auto_draft"))
    for lead in leads:
        if time.time() - started > time_budget:
            summary["stopped_early"] = "Time limit reached. The rest can be researched from the Leads page."
            break
        if lead.website:
            try:
                research_lead(db, lead)
                summary["researched"] += 1
            except research.FetchError:
                summary["failed_research"] += 1
        if lead.score >= scoring.QUALIFIED_AT:
            summary["qualified"] += 1
            if lead.email and auto_draft and not has_first_email(db, lead):
                try:
                    outreach.draft_outreach(db, lead)
                    summary["drafted"] += 1
                except outreach.OutreachBlocked:
                    pass
            elif not lead.email and (lead.socials or {}):
                summary["to_dm"] += 1
        db.commit()

    summary["state"] = "done"
    summary["finished"] = now().isoformat() + "Z"
    ss.put(db, "autopilot.last_run", summary)
    audit.log(db, "system", "autopilot.run", "lead", None, **{k: summary[k] for k in
                                                               ("added", "qualified", "drafted", "to_dm")})
    if summary["added"]:
        parts = [f"{summary['added']} new leads", f"{summary['qualified']} qualified"]
        if summary["drafted"]:
            parts.append(f"{summary['drafted']} first emails waiting for your approval")
        if summary["to_dm"]:
            parts.append(f"{summary['to_dm']} to message on X or Telegram")
        notify.push(db, "Autopilot found new leads", ", ".join(parts) + ".",
                    "action" if summary["drafted"] or summary["to_dm"] else "info",
                    "/approvals" if summary["drafted"] else "/leads")
    db.commit()
    return summary


def run_in_background(pasted: str = "", sources: list[str] | None = None) -> bool:
    """Start a run on a worker thread. Returns False if one is already running."""
    if not _lock.acquire(blocking=False):
        return False

    def work() -> None:
        from ..db import SessionLocal
        db = SessionLocal()
        try:
            run_autopilot(db, pasted, sources)
        except Exception as e:  # noqa: BLE001
            log.exception("autopilot failed")
            db.rollback()
            ss.put(db, "autopilot.last_run", {"state": "failed", "error": f"{type(e).__name__}: {e}"[:300],
                                              "finished": now().isoformat() + "Z"})
            db.commit()
        finally:
            db.close()
            _lock.release()

    threading.Thread(target=work, daemon=True, name="autopilot").start()
    return True


def is_running() -> bool:
    return _lock.locked()

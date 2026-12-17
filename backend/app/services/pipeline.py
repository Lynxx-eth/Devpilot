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


def find_duplicate(db: Session, email: str, domain: str, exclude_id: int | None = None,
                   source_detail: str = "") -> Lead | None:
    conds = []
    if email:
        conds.append(Lead.email == email)
    if domain:
        conds.append(Lead.domain == domain)
    if source_detail:  # businesses with no website or email: the same map listing
        conds.append(Lead.source_detail == source_detail)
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

def main_finding(lead: Lead) -> str:
    d = lead.details or {}
    if d.get("type") == "job":
        return f"{lead.company} is hiring a {d.get('title') or 'developer'} ({d.get('board') or 'job board'})."
    if not lead.website and d.get("type") == "token":
        return (f"{lead.company} doesn't have a website yet, so new buyers only see the chart and the socials. "
                "A landing page with the tokenomics, roadmap and buy links builds trust.")
    if not lead.website:
        return f"{lead.company} doesn't seem to have a website, so people searching online only see a map listing."
    analysis = lead.analyses[0] if lead.analyses else None
    return analysis.opportunities[0] if analysis and analysis.opportunities else ""


PITCH_PROMPTS = {
    "dm": "Write a casual, specific DM (max 60 words) from a freelance developer to the owner, for X, Telegram or "
          "Instagram. One concrete observation, one soft question.",
    "text": "Write a friendly WhatsApp/SMS message (max 55 words) from a local freelance web developer to a small "
            "business owner. Say who you are, the one observation, and ask if they'd like to see a free mock-up.",
    "call": "Write a 30-second phone call script for a freelance web developer calling a small business. Format: "
            "Opening (ask for the owner), Why I'm calling (the one observation), Offer (a free mock-up of what their "
            "site could look like), Ask (a 10-minute chat or a visit), and two short answers for 'not interested' and "
            "'how much?' (say it depends on what they need and you'll show options; never quote a number).",
    "apply": "Write a short job application (80-130 words) from a freelance developer replying to this job post. "
             "Name the role, connect it to 1-2 of the owner's real skills or portfolio items, offer to start with a "
             "small paid first milestone, and end with a simple question. Never claim experience not in the facts.",
}


def pitch_draft(db: Session, lead: Lead, channel: str = "dm") -> tuple[str, str]:
    """A DM, text message, call script or job application. Always sent by the owner; DevPilot never sends these."""
    channel = channel if channel in PITCH_PROMPTS else "dm"
    finding = main_finding(lead)
    o = outreach.owner(db)
    if ai.active_provider(db) != "none":
        try:
            facts = {"owner": {"name": o.name, "headline": o.headline, "skills": o.skills},
                     "business": lead.company, "type": lead.industry, "finding": finding,
                     "portfolio": [w.title for w in outreach.relevant_portfolio(db, lead, 2)]}
            post = ai.untrusted("the job post", lead.notes, 2500) if channel == "apply" and lead.notes else ""
            data, provider = ai.complete_json(
                db, f"pitch_{channel}",
                PITCH_PROMPTS[channel] + " Use only the facts given. No prices, no deadlines, no links unless in "
                'facts. Return {"text": str}.',
                "Facts (trusted):\n" + json.dumps(facts, ensure_ascii=False) + ("\n\n" + post if post else ""))
            text = str(data.get("text", "")).strip()
            if text:
                return text[:1500], provider
        except ai.AIUnavailable:
            pass
    me = o.name or "a freelance web developer"
    obs = finding[0].lower() + finding[1:] if finding else f"I had a look at {lead.company} online"
    if channel == "apply":
        d = lead.details or {}
        skills = ", ".join((o.skills or [])[:4])
        work = [w.title for w in outreach.relevant_portfolio(db, lead, 2)]
        return (f"Hi {lead.company} team,\n\nI saw your post for a {d.get('title') or 'developer'}"
                f"{(' on ' + d['board']) if d.get('board') else ''}. I'm {me}"
                f"{(', ' + o.headline) if o.headline else ''}{('. I work with ' + skills) if skills else ''}.\n\n"
                + (f"Related work: {'; '.join(work)}.\n\n" if work else "")
                + "I work as a contractor and I'm happy to start with a small paid first milestone so you can see "
                  "how I work before committing to more.\n\nWould a short call this week work for you?", "")
    if channel == "call":
        return ("OPENING: Hi, is this the owner or manager? My name is " + me + ", I'm a local web developer.\n\n"
                f"WHY I'M CALLING: I was looking at {lead.company} online and noticed {obs.rstrip('.')}.\n\n"
                "OFFER: I'd like to put together a free mock-up of what your site could look like, with your menu "
                "or listings, photos, opening hours and a contact or booking button.\n\n"
                "ASK: Could I show it to you? It takes 10 minutes, by phone or I can stop by.\n\n"
                "IF 'NOT INTERESTED': No problem at all, thanks for your time. Can I leave my number in case that "
                "changes?\n\n"
                "IF 'HOW MUCH?': It depends on what you need. I'll show you a couple of options with the mock-up so "
                "you can decide.", "")
    if channel == "text":
        return (f"Hi! I'm {me}, a web developer. I noticed {obs.rstrip('.')}. I'd be happy to make you a free "
                f"mock-up of a simple site for {lead.company}, no obligation. Would you like to see it?", "")
    return (f"Hey! I'm {me}{(' (' + o.headline + ')') if o.headline else ''}. Checked out {lead.company}: "
            f"{obs} I build this kind of thing. Open to a quick chat about it?", "")


def dm_draft(db: Session, lead: Lead) -> tuple[str, str]:
    return pitch_draft(db, lead, "dm")


# ------------------------------------------------------------------ Autopilot

_lock = threading.Lock()


ALL_SOURCES = ("defillama", "hn_hiring", "show_hn", "dexscreener", "job_boards", "maps")


def _local_searches(db: Session, rotate: bool) -> list[tuple[str, str]]:
    """(business type, area) pairs to search. Autopilot walks through your saved areas × business types, a few per
    run, so over a week it covers all of them. Without saved areas it uses your last manual search."""
    areas = [a for a in (ss.get(db, "local.auto_areas") or []) if a.strip()]
    cats = [c for c in (ss.get(db, "local.auto_categories") or []) if c in discovery.LOCAL_CATEGORIES]
    if not rotate or not areas or not cats:
        return [(ss.get(db, "local.category"), ss.get(db, "local.area"))]
    pairs = [(c, a) for a in areas for c in cats]
    start = int(ss.get(db, "local.cursor") or 0) % len(pairs)
    n = min(int(ss.get(db, "local.per_run") or 2), len(pairs))
    ss.put(db, "local.cursor", (start + n) % len(pairs))
    return [pairs[(start + i) % len(pairs)] for i in range(n)]


def _maps(db: Session, rotate: bool) -> tuple[list[dict], dict]:
    key = ss.get(db, "google.places_key") or ""
    radius = float(ss.get(db, "local.radius_km"))
    items, stats, errors = [], {"provider": "google" if key else "osm", "searched": []}, []
    for category, area in _local_searches(db, rotate):
        label = discovery.LOCAL_CATEGORIES.get(category, ("?",))[0]
        try:
            found, stats["provider"] = discovery.local_businesses(category, area, radius, key)
            items += found
            stats["searched"].append(f"{label} in {area}: {len(found)}")
        except discovery.SourceError as e:
            errors.append(str(e))
            stats["searched"].append(f"{label} in {area or '(no area set)'}: failed")
    if not items and errors:
        raise discovery.SourceError(errors[0])
    stats["no_website"] = sum(1 for i in items if not i["website"])
    if errors:
        stats["warning"] = errors[0]
    return items, stats


def _round_robin(groups: list[list[dict]]) -> list[dict]:
    """Interleave sources so one big source can't use up the whole 'new leads per run' limit."""
    out, i = [], 0
    while any(i < len(g) for g in groups):
        out += [g[i] for g in groups if i < len(g)]
        i += 1
    return out


def discover(db: Session, sources: list[str], pasted: str = "") -> tuple[list[dict], dict]:
    """Collect candidates from each enabled source. One failing source doesn't stop the others."""
    groups: list[list[dict]] = []
    per_source: dict[str, dict] = {}
    keywords = discovery.keyword_list(ss.get(db, "autopilot.keywords"))
    job_words = discovery.keyword_list(ss.get(db, "autopilot.job_keywords"))
    jobs = {
        "defillama": lambda: discovery.defillama(int(ss.get(db, "autopilot.defillama_days")),
                                                 float(ss.get(db, "autopilot.defillama_max_tvl"))),
        "hn_hiring": lambda: discovery.hn_hiring(keywords),
        "show_hn": lambda: discovery.show_hn(discovery.keyword_list(ss.get(db, "autopilot.showhn_queries"))),
        "dexscreener": lambda: discovery.dexscreener(float(ss.get(db, "autopilot.dex_min_liquidity"))),
        "job_boards": lambda: discovery.job_boards(job_words, bool(ss.get(db, "autopilot.jobs_include_fulltime"))),
        "maps": lambda: _maps(db, rotate=True),
        "maps_now": lambda: _maps(db, rotate=False),
    }
    for name in sources:
        if name not in jobs:
            continue
        try:
            items = jobs[name]()
            if name in ("maps", "maps_now"):
                items, stats = items
                per_source[name] = {"found": len(items), **stats}
            elif name == "job_boards":
                items, boards = items
                per_source[name] = {"found": len(items), "boards": boards}
            else:
                per_source[name] = {"found": len(items)}
            groups.append(items)
        except discovery.SourceError as e:
            per_source[name] = {"found": 0, "error": str(e)}
    found = _round_robin(groups)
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
        # Map listings, job posts and tokens without a site or email are matched on their listing/post address.
        detail = c.get("source_detail", "") if (c["source"] == "maps" or not (domain or email)) else ""
        key = domain or email or detail
        if not key or key in seen or (email and email in suppressed):
            continue
        seen.add(key)
        if find_duplicate(db, email, domain, source_detail=detail):
            continue
        lead = Lead(company=c["company"] or domain, email=email, website=c.get("website", ""), domain=domain,
                    industry=c.get("industry", ""), notes=c.get("notes", ""), source=c["source"],
                    source_detail=c.get("source_detail", ""), socials=c.get("socials") or {}, kind="client",
                    phone=c.get("phone", ""), address=c.get("address", ""), maps_url=c.get("maps_url", ""),
                    place=c.get("place") or {}, details=c.get("details") or {})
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
               "qualified": 0, "drafted": 0, "to_dm": 0, "to_call": 0, "to_apply": 0, "failed_research": 0}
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
        elif lead.status == "new":
            lead.status = "qualified" if lead.score >= scoring.QUALIFIED_AT else "researched"
        if lead.score >= scoring.QUALIFIED_AT:
            summary["qualified"] += 1
            if lead.email and auto_draft and not has_first_email(db, lead):
                try:
                    outreach.draft_outreach(db, lead)
                    summary["drafted"] += 1
                except outreach.OutreachBlocked:
                    pass
            elif (lead.details or {}).get("type") == "job":
                summary["to_apply"] += 1
            elif not lead.email and lead.phone:
                summary["to_call"] += 1
            elif not lead.email and (lead.socials or {}):
                summary["to_dm"] += 1
        db.commit()

    summary["state"] = "done"
    summary["finished"] = now().isoformat() + "Z"
    ss.put(db, "autopilot.last_run", summary)
    audit.log(db, "system", "autopilot.run", "lead", None, **{k: summary[k] for k in
                                                               ("added", "qualified", "drafted", "to_dm", "to_call", "to_apply")})
    if summary["added"]:
        parts = [f"{summary['added']} new leads", f"{summary['qualified']} qualified"]
        if summary["drafted"]:
            parts.append(f"{summary['drafted']} first emails waiting for your approval")
        if summary["to_dm"]:
            parts.append(f"{summary['to_dm']} to message on social media")
        if summary["to_call"]:
            parts.append(f"{summary['to_call']} local businesses to call or text")
        if summary["to_apply"]:
            parts.append(f"{summary['to_apply']} jobs to apply for")
        notify.push(db, "Autopilot found new leads", ", ".join(parts) + ".",
                    "action" if summary["drafted"] or summary["to_dm"] or summary["to_call"] or summary["to_apply"] else "info",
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

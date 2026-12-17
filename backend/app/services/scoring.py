"""Explainable lead scoring. Pure code, no AI: every point has a written reason."""
from __future__ import annotations

from ..models import Lead, LeadAnalysis

QUALIFIED_AT = 50


def score_lead(lead: Lead, analysis: LeadAnalysis | None, portfolio_industries: set[str]) -> tuple[int, list[dict]]:
    reasons: list[dict] = []

    def add(points: int, text: str) -> None:
        reasons.append({"points": points, "reason": text})

    socials = lead.socials or {}
    details = lead.details or {}
    if details.get("type") == "job":
        return _score_job(lead, details, analysis)
    if lead.email:
        add(15, "Has a direct contact email")
    elif lead.phone:
        add(10, "No email, but has a phone number to call or message")
    elif socials.get("x") or socials.get("telegram") or socials.get("instagram") or socials.get("facebook"):
        add(10, "No email, but reachable by social media DM")
    else:
        add(0, "No contact email yet. Add one before outreach")

    if lead.kind == "agency":
        add(10, "Agency: a partnership could bring repeat work")

    if lead.source == "hn_hiring":
        add(20, "Publicly hiring developers right now, so budget exists")
    elif lead.source == "defillama":
        add(5, "Newly listed crypto project")

    if details.get("type") == "token":
        add(10, "Paid for a DEX Screener token profile: an active team with a budget")
        if details.get("boosts"):
            add(15, f"Paid for {details['boosts']} DEX Screener boosts: they spend money on marketing")
        if (details.get("liquidity") or 0) >= 50_000:
            add(5, f"Healthy liquidity (about ${details['liquidity']:,.0f})")
        if not lead.website:
            add(30, "No website yet: a landing page or dapp is an easy, clear first project")

    place = lead.place or {}
    if lead.source == "maps":
        if not lead.website:
            add(40, "No website: customers searching online only find a map pin")
        reviews = place.get("reviews") or 0
        if reviews >= 50:
            add(15, f"Busy business ({reviews} Google reviews): can afford a site and loses customers without one")
        elif reviews >= 10:
            add(5, f"Established ({reviews} Google reviews)")

    ind = (lead.industry or "").strip().lower()
    if ind and ind in portfolio_industries:
        add(15, f"You have verified portfolio work in {lead.industry}")

    if analysis and not analysis.error:
        s = analysis.signals or {}
        add(10, "Website is live and was analyzed")
        if not s.get("mobile_viewport"):
            add(15, "Site isn't mobile-friendly: clear improvement to offer")
        if not s.get("https"):
            add(10, "No HTTPS: easy, concrete fix to mention")
        if s.get("load_seconds", 0) > 3 or s.get("page_kb", 0) > 3000:
            add(10, "Slow or heavy pages: performance work is an opening")
        year = s.get("copyright_year")
        from datetime import date
        if year and year < date.today().year - 1:
            add(10, f"Site looks stale (footer says {year})")
        if not s.get("has_contact_form") and not s.get("has_booking"):
            add(5, "No contact form or booking flow")
        if s.get("has_shop"):
            add(5, "Sells online: technical work tends to have budget")
        if s.get("waitlist"):
            add(15, "Pre-launch with a waitlist: the product still needs building")
            if not s.get("has_referral"):
                add(10, "Waitlist has no referral loop: a concrete, quick win to pitch")
        if s.get("web3"):
            add(15, "Crypto/web3 project: matches your focus")
            if not s.get("has_app_link"):
                add(5, "No app or dashboard yet")
            if not s.get("has_docs"):
                add(5, "No docs page")
    elif analysis and analysis.error:
        add(0, f"Website check failed: {analysis.error}")
    elif lead.website:
        add(0, "Not researched yet")

    total = max(0, min(100, sum(r["points"] for r in reasons)))
    return total, reasons


def _score_job(lead: Lead, d: dict, analysis: LeadAnalysis | None) -> tuple[int, list[dict]]:
    """Job posts: a qualified job is paid work you can apply for today."""
    reasons: list[dict] = []

    def add(points: int, text: str) -> None:
        reasons.append({"points": points, "reason": text})

    add(15, f"Open job post on {d.get('board') or 'a job board'}: you can apply right away")
    add(10, "Actively hiring, so the budget is already approved")
    if d.get("contract"):
        add(20, "Contract or freelance role: fits a freelancer")
    if d.get("web3"):
        add(20, "Crypto/web3 work: matches your focus")
    if len(d.get("matched") or []) >= 2:
        add(5, f"Matches several of your keywords ({', '.join(d['matched'][:3])})")
    if d.get("salary"):
        add(5, f"Pay is listed ({d['salary']})")
    if lead.email:
        add(5, "Has a direct contact email too")
    if analysis and not analysis.error and (analysis.signals or {}).get("web3"):
        add(5, "Their website confirms a crypto/web3 company")
    total = max(0, min(100, sum(r["points"] for r in reasons)))
    return total, reasons

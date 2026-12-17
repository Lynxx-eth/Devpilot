"""Explainable lead scoring. Pure code, no AI: every point has a written reason."""
from __future__ import annotations

from ..models import Lead, LeadAnalysis

QUALIFIED_AT = 50


def score_lead(lead: Lead, analysis: LeadAnalysis | None, portfolio_industries: set[str]) -> tuple[int, list[dict]]:
    reasons: list[dict] = []

    def add(points: int, text: str) -> None:
        reasons.append({"points": points, "reason": text})

    if lead.email:
        add(15, "Has a direct contact email")
    else:
        add(0, "No contact email yet. Add one before outreach")

    if lead.kind == "agency":
        add(10, "Agency: a partnership could bring repeat work")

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
    elif analysis and analysis.error:
        add(0, f"Website check failed: {analysis.error}")
    else:
        add(0, "Not researched yet")

    total = max(0, min(100, sum(r["points"] for r in reasons)))
    return total, reasons

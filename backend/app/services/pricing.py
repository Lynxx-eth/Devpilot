"""Pricing engine. Arithmetic is always plain code; AI may only help turn a brief into line items."""
from __future__ import annotations

import math
import re

from sqlalchemy.orm import Session

from . import ai

RISK_MULTIPLIER = {"low": 1.0, "medium": 1.15, "high": 1.35}

# Rough starting hours per feature. The owner edits every line before approving.
FEATURE_HOURS: list[tuple[str, str, int]] = [
    (r"\b(login|sign ?in|sign ?up|auth|accounts?)\b", "User accounts and login", 12),
    (r"\b(roles?|permissions?|admin rights)\b", "Roles and permissions", 10),
    (r"\b(admin|dashboard|back ?office)\b", "Admin dashboard", 24),
    (r"\b(client portal|customer portal|portal)\b", "Client portal screens", 30),
    (r"\b(payments?|stripe|checkout|subscriptions?|billing)\b", "Payments integration", 16),
    (r"\b(e-?commerce|shop|store|products? catalog|cart)\b", "Online store", 32),
    (r"\b(booking|appointments?|reservations?|calendar)\b", "Booking and scheduling", 14),
    (r"\b(blog|cms|content management|articles)\b", "Content management (CMS)", 10),
    (r"\b(landing page|homepage|marketing site|website)\b", "Marketing pages", 12),
    (r"\b(api|integrations?|webhooks?|zapier|crm|hubspot|salesforce)\b", "Third-party integration", 10),
    (r"\b(search|filters?)\b", "Search and filtering", 8),
    (r"\b(notifications?|emails?|sms)\b", "Email or SMS notifications", 6),
    (r"\b(uploads?|files?|documents?|images?)\b", "File uploads", 6),
    (r"\b(chat|messaging|real-?time|live)\b", "Real-time messaging", 16),
    (r"\b(analytics|reports?|charts?|metrics)\b", "Reports and analytics", 10),
    (r"\b(multi-?language|translations?|i18n)\b", "Multiple languages", 8),
    (r"\b(mobile app|ios|android|react native|flutter)\b", "Mobile app", 80),
    (r"\b(ai|chatbot|gpt|llm|openai|gemini)\b", "AI feature", 20),
    (r"\b(redesign|ui|ux|design)\b", "UI design", 14),
    (r"\b(migrat|import existing|legacy)\b", "Data migration", 10),
]


def change_hours(text: str) -> float:
    """Rough hours for a mid-project change: matched features (or a small default) plus 15% testing."""
    build = sum(hours for pattern, _, hours in FEATURE_HOURS if re.search(pattern, text or "", re.I)) or 4
    return round(build * 1.15, 1)


def items_from_rules(brief: str) -> list[dict]:
    items = [{"name": "Discovery and requirements", "hours": 4, "note": "Kick-off call and written scope"}]
    for pattern, name, hours in FEATURE_HOURS:
        if re.search(pattern, brief or "", re.I):
            items.append({"name": name, "hours": hours, "note": "Matched from the brief"})
    if len(items) == 1:
        items.append({"name": "Core build (unspecified)", "hours": 20, "note": "Brief too vague. Adjust after the call"})
    build = sum(i["hours"] for i in items)
    items.append({"name": "Testing and QA", "hours": max(4, round(build * 0.15)), "note": "15% of build time"})
    items.append({"name": "Deployment and handover", "hours": 4, "note": "Hosting, docs, walkthrough"})
    items.append({"name": "Project management", "hours": max(2, round(build * 0.1)), "note": "10% of build time"})
    return items


def items_from_ai(db: Session, brief: str) -> tuple[list[dict], str, list[str]]:
    data, provider = ai.complete_json(
        db, "pricing_extract",
        "You are helping a freelance developer scope a project. Break the client's brief into 4-12 line items "
        "with realistic hours for one experienced developer. Include discovery, testing and deployment. "
        'Return {"items":[{"name":str,"hours":number,"note":str}],"risks":[str]}.',
        ai.untrusted("client brief", brief),
    )
    items = []
    for it in data.get("items", [])[:15]:
        try:
            hours = max(0.5, min(400.0, float(it.get("hours", 0))))
        except (TypeError, ValueError):
            continue
        items.append({"name": str(it.get("name", ""))[:120] or "Item", "hours": round(hours, 1),
                      "note": str(it.get("note", ""))[:200]})
    if not items:
        raise ai.AIUnavailable("AI returned no line items")
    risks = [str(r)[:200] for r in data.get("risks", [])[:5]]
    return items, provider, risks


def compute(items: list[dict], hourly_rate: float, expenses: float, risk: str, contingency_pct: float,
            weekly_capacity: int) -> dict:
    base_hours = sum(float(i.get("hours", 0)) for i in items)
    mult = RISK_MULTIPLIER.get(risk, 1.15)
    adjusted = base_hours * mult * (1 + contingency_pct / 100)
    recommended = adjusted * hourly_rate + expenses
    competitive = base_hours * hourly_rate * 0.95 + expenses
    premium = recommended * 1.3
    weeks = max(1, math.ceil(adjusted / max(1, weekly_capacity)))

    def r(x: float) -> float:
        return float(round(x / 10) * 10)  # round to nearest 10

    return {
        "base_hours": round(base_hours, 1),
        "adjusted_hours": round(adjusted, 1),
        "risk_multiplier": mult,
        "weeks": weeks,
        "tiers": {
            "competitive": {"price": r(competitive), "explain": "Base hours at 5% under your rate, no risk buffer. "
                                                                 "Use to win price-sensitive work; your margin is thin."},
            "recommended": {"price": r(recommended), "explain": f"Your rate × hours, with a {risk}-risk multiplier "
                                                                  f"(×{mult}) and {contingency_pct:.0f}% contingency."},
            "premium": {"price": r(premium), "explain": "Recommended + 30% for priority scheduling, an extra revision "
                                                        "round and 30 days of post-launch support."},
        },
        "effective_rate": round(recommended / adjusted, 2) if adjusted else hourly_rate,
    }

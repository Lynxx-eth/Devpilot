"""Reply safety gate.

The AI may *classify* an email and *draft* a reply. Only this deterministic code decides whether that
reply may go out without the owner. Anything touching money, dates, scope, contracts, attachments or
unknown links is escalated, whatever the AI said.
"""
from __future__ import annotations

import re

INTENTS = {
    "acknowledge": "Simple acknowledgement (got it, will review)",
    "thanks": "Thank-you or friendly sign-off",
    "portfolio_request": "Asks for examples of previous work",
    "schedule_call": "Wants to talk or book a call",
    "general_question": "General question about how you work",
    "pricing": "Asks about price, rates or budget",
    "scope": "Describes or changes what should be built",
    "deadline": "Asks about timing or delivery dates",
    "contract": "Contract, NDA, terms or legal",
    "payment": "Invoice, payment or refund",
    "not_interested": "Declines or says no thanks",
    "unsubscribe": "Asks not to be contacted",
    "out_of_office": "Automatic out-of-office reply",
    "other": "Anything else",
}

# These intents always need the owner, even if someone adds them to the allow-list by mistake.
ALWAYS_ESCALATE = {"pricing", "scope", "deadline", "contract", "payment", "other"}

SENSITIVE_INBOUND = re.compile(
    r"\b(price|pricing|cost|quote|budget|rate|rates|estimate|invoice|payment|pay|refund|discount|deadline|"
    r"due date|by (monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|next week|end of)|"
    r"contract|nda|agreement|terms|sign|legal|lawyer|urgent|asap|guarantee|warranty)\b|[$€£¥₹]\s?\d",
    re.I,
)

COMMITMENT_IN_DRAFT = re.compile(
    r"[$€£¥₹]\s?\d|\d+\s?(usd|eur|gbp|dollars|euros|pounds)\b|\b(\d+\s?(day|days|week|weeks|month|months|hours?))\b|"
    r"\b(price|cost|quote|discount|deadline|deliver(ed)? by|guarantee|contract|invoice|refund|free of charge|"
    r"i will deliver|we will deliver|i can deliver|i'll deliver|by (monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday|tomorrow|next week))\b",
    re.I,
)

LINK = re.compile(r"https?://[^\s<>\"')]+", re.I)


def classify_by_rules(text: str) -> tuple[str, float]:
    """Keyword fallback when no AI provider is configured. Deliberately conservative."""
    t = (text or "").lower()
    rules = [
        ("unsubscribe", r"\b(unsubscribe|remove me|stop (emailing|contacting)|do not contact|don't contact|opt out)\b", 0.95),
        ("out_of_office", r"\b(out of (the )?office|on (annual )?leave|automatic reply|auto-reply|ooo)\b", 0.9),
        ("contract", r"\b(contract|nda|agreement|terms and conditions|sign)\b", 0.8),
        ("payment", r"\b(invoice|payment|paid|refund|bank transfer)\b", 0.8),
        ("pricing", r"\b(price|pricing|cost|quote|budget|how much|rates?)\b", 0.8),
        ("deadline", r"\b(deadline|when can you|how long|timeline|by when|launch date)\b", 0.75),
        ("not_interested", r"\b(not interested|no thanks|no thank you|not at this time|we're good|already have)\b", 0.85),
        ("portfolio_request", r"\b(portfolio|examples?|previous work|case stud(y|ies)|samples?)\b", 0.8),
        ("schedule_call", r"\b(call|meet|meeting|zoom|chat|schedule|calendar|available)\b", 0.75),
        ("scope", r"\b(we need|we want|build|feature|requirements?|integrat)\b", 0.7),
        ("thanks", r"^\W*(thanks|thank you|cheers|appreciate)", 0.8),
        ("acknowledge", r"\b(got it|will (take a look|review|get back)|noted|received)\b", 0.75),
    ]
    for intent, pattern, conf in rules:
        if re.search(pattern, t):
            return intent, conf
    return "other", 0.4


def evaluate(*, inbound_text: str, draft_text: str, intent: str, confidence: float, auto_send: bool,
             allowed_intents: list[str], min_confidence: float, allowed_links: list[str],
             has_attachments: bool = False, consecutive_auto_replies: int = 0) -> dict:
    checks: list[dict] = []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})

    check("Auto-send switched on", auto_send,
          "Auto-send is on in Settings" if auto_send else "Auto-send is off, so every reply waits for you")
    check("Hard-stop topics", intent not in ALWAYS_ESCALATE,
          f"'{intent}' always needs you" if intent in ALWAYS_ESCALATE else f"'{intent}' is not a hard-stop topic")
    check("Approved routine type", intent in allowed_intents,
          f"'{intent}' is on your routine list" if intent in allowed_intents else f"'{intent}' is not on your routine list")
    check("Confidence", confidence >= min_confidence,
          f"{confidence:.0%} (needs {min_confidence:.0%})")
    m = SENSITIVE_INBOUND.search(inbound_text or "")
    check("Client email mentions money, dates or contracts", m is None,
          f"Found '{m.group(0)}' in their message" if m else "Nothing sensitive found")
    m2 = COMMITMENT_IN_DRAFT.search(draft_text or "")
    check("Draft makes no commitments", m2 is None,
          f"Draft mentions '{m2.group(0)}'" if m2 else "No prices, dates or promises in the draft")
    allowed = {a.rstrip("/").lower() for a in allowed_links if a}
    bad_links = [u for u in LINK.findall(draft_text or "") if u.rstrip("/.,").lower() not in allowed]
    check("Links are yours", not bad_links,
          f"Unknown link: {bad_links[0]}" if bad_links else "Only your portfolio or booking links")
    check("No attachments", not has_attachments, "Their email has attachments" if has_attachments else "No attachments")
    check("Not a reply loop", consecutive_auto_replies < 2,
          f"{consecutive_auto_replies} automatic replies in a row already" if consecutive_auto_replies >= 2
          else "No recent run of automatic replies")

    failed = [c for c in checks if not c["passed"]]
    return {
        "allowed": not failed,
        "checks": checks,
        "reason": "All checks passed. Safe to send automatically." if not failed
        else "Needs you: " + failed[0]["detail"],
    }

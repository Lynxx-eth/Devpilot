"""Typed access to the settings table, with defaults and encrypted secrets."""
from typing import Any

from sqlalchemy.orm import Session

from ..models import Setting
from .crypto import decrypt, encrypt

DEFAULTS: dict[str, Any] = {
    # AI
    "ai.provider": "none",  # none | openai | gemini
    "ai.openai_model": "gpt-5-mini",
    "ai.gemini_model": "gemini-2.5-flash",
    # USD per 1M tokens; the owner should copy current numbers from each provider's pricing page.
    "ai.openai_price_in": 0.25,
    "ai.openai_price_out": 2.0,
    "ai.gemini_price_in": 0.30,
    "ai.gemini_price_out": 2.50,
    "ai.daily_budget": 1.0,
    "ai.monthly_budget": 10.0,
    # Outreach
    "outreach.daily_send_cap": 20,
    "outreach.followup_days": [3, 7],
    "outreach.signature": "",
    "outreach.unsubscribe_line": "If this isn't relevant, reply \"unsubscribe\" and I won't contact you again.",
    "outreach.require_approval": True,  # initial cold outreach always needs approval; this cannot be disabled in the UI
    # Replies
    "replies.auto_send": False,
    "replies.allowed_intents": ["acknowledge", "portfolio_request", "schedule_call", "thanks"],
    "replies.min_confidence": 0.85,
    "replies.booking_link": "",
    # Autopilot: find leads from public sources, research them and draft first emails for approval
    "autopilot.enabled": False,
    "autopilot.sources": ["defillama", "hn_hiring", "show_hn", "dexscreener", "job_boards"],
    "autopilot.max_new_leads": 30,  # per run
    "autopilot.runs_per_day": 1,  # 1, 2 or 4
    "autopilot.job_keywords": ("web3, blockchain, crypto, solidity, smart contract, defi, solana, ethereum, nft, "
                               "react, next.js, typescript, node, full stack, frontend, web developer, wordpress, "
                               "shopify, landing page"),
    "autopilot.jobs_include_fulltime": False,  # off: only contract/freelance work and web3 jobs
    "autopilot.dex_min_liquidity": 10_000,  # skip tokens with less liquidity (likely dead or rugged)
    "autopilot.defillama_days": 45,  # only projects listed in the last N days
    "autopilot.defillama_max_tvl": 5_000_000,  # smaller projects are likelier to need a freelancer
    "autopilot.keywords": "crypto, web3, blockchain, defi, solidity, ethereum, solana, nft, wallet, token, dapp",
    "autopilot.showhn_queries": "waitlist, early access, coming soon",
    "autopilot.auto_draft": True,
    "autopilot.last_run": None,
    # Local businesses from maps (OpenStreetMap is free; Google Places is used when a key is saved)
    "local.category": "restaurants",
    "local.area": "",
    "local.radius_km": 5,
    # Automatic local search: each Autopilot run takes the next (business type, area) pairs from these lists
    "local.auto_areas": [],
    "local.auto_categories": ["restaurants", "real_estate"],
    "local.per_run": 2,
    "local.cursor": 0,
    # Notifications
    "notify.telegram_enabled": False,
    "notify.telegram_chat_id": "",
    "notify.email_enabled": False,
    # Gmail
    "gmail.client_id": "",
    "gmail.script_url": "",
    "gmail.address": "",
    "gmail.last_sync": None,
}

SECRET_KEYS = {"ai.openai_key", "ai.gemini_key", "notify.telegram_token", "gmail.client_secret", "gmail.refresh_token", "gmail.script_key",
               "google.places_key"}


def get(db: Session, key: str, default: Any = None) -> Any:
    row = db.get(Setting, key)
    if row is None:
        return DEFAULTS.get(key, default)
    if key in SECRET_KEYS:
        return decrypt(row.value or "")
    return row.value


def put(db: Session, key: str, value: Any) -> None:
    stored = encrypt(value or "") if key in SECRET_KEYS else value
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=stored))
    else:
        row.value = stored
    db.flush()


def has_secret(db: Session, key: str) -> bool:
    return bool(get(db, key))


def public_settings(db: Session) -> dict[str, Any]:
    """All non-secret settings plus a boolean for each secret (never the secret itself)."""
    out = {k: get(db, k) for k in DEFAULTS}
    for k in SECRET_KEYS:
        out[k + "_set"] = has_secret(db, k)
    return out

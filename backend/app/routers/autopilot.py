from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Lead
from ..security import require_owner
from ..services import discovery, pipeline
from ..services import settings_store as ss

router = APIRouter(prefix="/api/autopilot", tags=["autopilot"], dependencies=[Depends(require_owner)])

SOURCES = {
    "defillama": {"label": "New crypto projects (DefiLlama)",
                  "explain": "Protocols listed recently with small TVL, with their website and X account."},
    "hn_hiring": {"label": "Companies hiring (Hacker News)",
                  "explain": "This month's 'Who is hiring' posts that match your keywords. They already have budget."},
    "show_hn": {"label": "New launches with a waitlist (Show HN)",
                "explain": "Recent launch posts that mention a waitlist or early access: pre-launch products."},
    "dexscreener": {"label": "New tokens and meme coins (DEX Screener)",
                    "explain": "Tokens whose teams just paid for a DEX Screener profile or boost, so they have a budget. "
                               "Those with no website, or a weak one, need a landing page, dapp or bot."},
    "job_boards": {"label": "Contract and web3 jobs (job boards)",
                   "explain": "Remote OK, Remotive and We Work Remotely posts matching your job keywords. DevPilot "
                              "drafts an application; you apply on their page."},
    "maps": {"label": "Local businesses (maps)",
             "explain": "Businesses with no website or a weak one, with phone numbers. Each run searches the next areas and "
                      "business types from your automatic list."},
}


class LocalIn(BaseModel):
    category: str
    area: str = Field(min_length=2, max_length=200)
    radius_km: float = Field(default=5, ge=1, le=30)


class RunIn(BaseModel):
    pasted: str = Field(default="", max_length=50_000)
    sources: list[str] | None = None


@router.get("")
def status(db: Session = Depends(get_db)):
    found = dict(db.query(Lead.source, func.count(Lead.id)).group_by(Lead.source).all())
    return {
        "running": pipeline.is_running(),
        "last_run": ss.get(db, "autopilot.last_run"),
        "sources": [{"key": k, **v, "leads": found.get(k, 0)} for k, v in SOURCES.items()],
        "pasted_leads": found.get("url", 0),
        "local": {
            "categories": [{"key": k, "label": v[0]} for k, v in discovery.LOCAL_CATEGORIES.items()],
            "category": ss.get(db, "local.category"),
            "area": ss.get(db, "local.area"),
            "radius_km": ss.get(db, "local.radius_km"),
            "google_key_set": bool(ss.get(db, "google.places_key")),
            "auto_areas": ss.get(db, "local.auto_areas") or [],
            "auto_categories": ss.get(db, "local.auto_categories") or [],
            "per_run": ss.get(db, "local.per_run"),
        },
    }


@router.post("/local")
def run_local(data: LocalIn, db: Session = Depends(get_db)):
    """Save the local search and run it now."""
    if data.category not in discovery.LOCAL_CATEGORIES:
        raise HTTPException(400, "Unknown business type")
    ss.put(db, "local.category", data.category)
    ss.put(db, "local.area", data.area.strip())
    ss.put(db, "local.radius_km", data.radius_km)
    db.commit()
    if not pipeline.run_in_background("", ["maps_now"]):
        raise HTTPException(409, "Autopilot is already running. Wait for it to finish")
    return {"started": True}


@router.post("/run")
def run(data: RunIn):
    if data.sources == ["all"]:  # "Find everything": every source, whatever is ticked
        sources = list(SOURCES)
    else:
        sources = [s for s in data.sources if s in SOURCES] if data.sources is not None else None
    if not pipeline.run_in_background(data.pasted, sources):
        raise HTTPException(409, "Autopilot is already running. Wait for it to finish")
    return {"started": True}

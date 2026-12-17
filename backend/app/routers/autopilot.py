from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Lead
from ..security import require_owner
from ..services import pipeline
from ..services import settings_store as ss

router = APIRouter(prefix="/api/autopilot", tags=["autopilot"], dependencies=[Depends(require_owner)])

SOURCES = {
    "defillama": {"label": "New crypto projects (DefiLlama)",
                  "explain": "Protocols listed recently with small TVL, with their website and X account."},
    "hn_hiring": {"label": "Companies hiring (Hacker News)",
                  "explain": "This month's 'Who is hiring' posts that match your keywords. They already have budget."},
    "show_hn": {"label": "New launches with a waitlist (Show HN)",
                "explain": "Recent launch posts that mention a waitlist or early access: pre-launch products."},
}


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
    }


@router.post("/run")
def run(data: RunIn):
    sources = [s for s in data.sources if s in SOURCES] if data.sources is not None else None
    if not pipeline.run_in_background(data.pasted, sources):
        raise HTTPException(409, "Autopilot is already running. Wait for it to finish")
    return {"started": True}

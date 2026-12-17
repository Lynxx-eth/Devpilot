from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import OwnerProfile, PortfolioEntry, Service
from ..security import require_owner
from ..services import audit
from ..serialize import row

router = APIRouter(prefix="/api", tags=["profile"], dependencies=[Depends(require_owner)])

PROFILE_FIELDS = ["name", "email", "headline", "bio", "skills", "writing_style", "timezone", "currency",
                  "hourly_rate", "weekly_capacity_hours", "availability"]


class ProfileIn(BaseModel):
    name: str = Field(max_length=120)
    email: str = Field(default="", max_length=200)
    headline: str = Field(default="", max_length=200)
    bio: str = Field(default="", max_length=4000)
    skills: list[str] = []
    writing_style: str = Field(default="", max_length=1000)
    timezone: str = "UTC"
    currency: str = Field(default="USD", max_length=8)
    hourly_rate: float = Field(default=50, ge=0, le=10000)
    weekly_capacity_hours: int = Field(default=30, ge=1, le=100)
    availability: str = Field(default="", max_length=200)


@router.get("/profile")
def get_profile(owner: OwnerProfile = Depends(require_owner)):
    return {k: getattr(owner, k) for k in PROFILE_FIELDS} | {"totp_enabled": owner.totp_enabled}


@router.put("/profile")
def put_profile(data: ProfileIn, owner: OwnerProfile = Depends(require_owner), db: Session = Depends(get_db)):
    for k, v in data.model_dump().items():
        if k == "skills":
            v = [s.strip() for s in v if s.strip()][:40]
        setattr(owner, k, v)
    audit.log(db, "owner", "profile.updated")
    db.commit()
    return get_profile(owner)


class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    price_from: float = Field(default=0, ge=0)
    price_to: float = Field(default=0, ge=0)
    typical_hours: int = Field(default=0, ge=0)
    active: bool = True


@router.get("/services")
def list_services(db: Session = Depends(get_db)):
    return [row(s) for s in db.query(Service).order_by(Service.id).all()]


@router.post("/services")
def create_service(data: ServiceIn, db: Session = Depends(get_db)):
    s = Service(**data.model_dump())
    db.add(s)
    db.commit()
    return row(s)


@router.put("/services/{sid}")
def update_service(sid: int, data: ServiceIn, db: Session = Depends(get_db)):
    s = db.get(Service, sid) or _404()
    for k, v in data.model_dump().items():
        setattr(s, k, v)
    db.commit()
    return row(s)


@router.delete("/services/{sid}")
def delete_service(sid: int, db: Session = Depends(get_db)):
    s = db.get(Service, sid) or _404()
    db.delete(s)
    db.commit()
    return {"ok": True}


class PortfolioIn(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(default="", max_length=3000)
    contribution: str = Field(default="", max_length=3000)
    technologies: list[str] = []
    industry: str = Field(default="", max_length=80)
    url: str = Field(default="", max_length=400)
    image_url: str = Field(default="", max_length=400)
    verified: bool = False


@router.get("/portfolio")
def list_portfolio(db: Session = Depends(get_db)):
    return [row(p) for p in db.query(PortfolioEntry).order_by(PortfolioEntry.id.desc()).all()]


@router.post("/portfolio")
def create_portfolio(data: PortfolioIn, db: Session = Depends(get_db)):
    p = PortfolioEntry(**data.model_dump())
    db.add(p)
    db.flush()
    audit.log(db, "owner", "portfolio.added", "portfolio", p.id, title=p.title)
    db.commit()
    return row(p)


@router.put("/portfolio/{pid}")
def update_portfolio(pid: int, data: PortfolioIn, db: Session = Depends(get_db)):
    p = db.get(PortfolioEntry, pid) or _404()
    for k, v in data.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return row(p)


@router.delete("/portfolio/{pid}")
def delete_portfolio(pid: int, db: Session = Depends(get_db)):
    p = db.get(PortfolioEntry, pid) or _404()
    db.delete(p)
    db.commit()
    return {"ok": True}


def _404():
    raise HTTPException(404, "Not found")

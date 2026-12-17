from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from . import scheduler
from .config import get_settings
from .db import engine, init_db
from .ratelimit import RateLimitMiddleware
from .routers import auth, autopilot, delivery, leads, messages, profile, system


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    if get_settings().run_scheduler:
        scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="DevPilot API", version="1.0.0", lifespan=lifespan)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=[get_settings().frontend_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

for r in (auth.router, profile.router, leads.router, messages.router, delivery.router, system.router,
          autopilot.router):
    app.include_router(r)


@app.get("/api/health")
def health():
    """Used by the host platform to decide whether to restart the app."""
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        return JSONResponse({"ok": False, "database": "unreachable"}, status_code=503)
    return {"ok": True, "database": "ok", "scheduler": scheduler.is_running()}

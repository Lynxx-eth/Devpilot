"""Background jobs. They only run while the backend is running (your PC must be on when running locally)."""
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from .config import get_settings
from .db import SessionLocal
from .services import backup, conversations, gmail, notify, outreach

log = logging.getLogger("devpilot.scheduler")
_scheduler: BackgroundScheduler | None = None


def _job(name: str, fn) -> None:
    db = SessionLocal()
    try:
        fn(db)
        db.commit()
    except gmail.GmailError as e:
        db.rollback()
        notify.push(db, "Gmail sync stopped", str(e), "warning", "/settings#gmail", dedupe_key="gmail-error")
        db.commit()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        log.exception("job %s failed", name)
        try:
            notify.push(db, f"Background job failed: {name}", f"{type(e).__name__}: {e}"[:300], "warning",
                        "/notifications", dedupe_key=f"job-failed:{name}")
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
    finally:
        db.close()


def _daily_backup(_db) -> None:  # noqa: ANN001
    if not get_settings().database_url.startswith("sqlite:///"):
        return
    backup.make_backup(prefix="auto")
    backup.prune_automatic()


RUN_HOURS = {1: (7,), 2: (7, 19), 4: (1, 7, 13, 19)}  # UTC


def _autopilot(db) -> None:  # noqa: ANN001
    from datetime import datetime, timezone

    from .services import pipeline
    from .services import settings_store as ss

    hours = RUN_HOURS.get(int(ss.get(db, "autopilot.runs_per_day") or 1), RUN_HOURS[1])
    if datetime.now(timezone.utc).hour not in hours:
        return
    if not ss.get(db, "autopilot.enabled") or not pipeline._lock.acquire(blocking=False):
        return
    try:
        pipeline.run_autopilot(db)
    finally:
        pipeline._lock.release()


def is_running() -> bool:
    return bool(_scheduler and _scheduler.running)


def start() -> None:
    global _scheduler
    if _scheduler:
        return
    _scheduler = BackgroundScheduler(timezone="UTC")
    _scheduler.add_job(lambda: _job("sync", conversations.sync_gmail), "interval", minutes=5, id="sync",
                       max_instances=1, coalesce=True)
    _scheduler.add_job(lambda: _job("backlog", outreach.send_approved_backlog), "interval", minutes=15, id="backlog",
                       max_instances=1, coalesce=True)
    _scheduler.add_job(lambda: _job("followups", outreach.create_due_followups), "interval", hours=1, id="followups",
                       max_instances=1, coalesce=True)
    _scheduler.add_job(lambda: _job("autopilot", _autopilot), "cron", minute=0, id="autopilot",
                       max_instances=1, coalesce=True, misfire_grace_time=50 * 60)
    _scheduler.add_job(lambda: _job("backup", _daily_backup), "cron", hour=3, minute=0, id="backup",
                       max_instances=1, coalesce=True)
    _scheduler.start()


def stop() -> None:
    global _scheduler
    if _scheduler:
        _scheduler.shutdown(wait=False)
        _scheduler = None

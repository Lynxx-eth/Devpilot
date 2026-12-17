"""Turn ORM rows into plain dicts for JSON responses."""
from datetime import date, datetime

from sqlalchemy import inspect


def _val(v):
    if isinstance(v, datetime):
        return v.isoformat() + "Z"
    if isinstance(v, date):
        return v.isoformat()
    return v


def row(obj, exclude: tuple[str, ...] = ()) -> dict:
    return {c.key: _val(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs if c.key not in exclude}

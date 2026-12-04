"""Playbook aggregate betting splits only (free tier)."""
from datetime import datetime, timezone
from pathlib import Path
import json
import re

from .http import get_json

BASE = "https://api.playbook-api.com/v1"


def fetch_splits(api_key: str) -> list[dict]:
    if not api_key:
        return []
    headers = {"x-api-key": api_key, "X-Token": api_key, "Authorization": api_key}
    payload = get_json(f"{BASE}/splits", params={"league": "NCAAB", "api_key": api_key}, headers=headers)
    return payload.get("data", []) if isinstance(payload, dict) else []


def _utc(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def sanitize_splits_error(error):
    """Redact API credentials that requests may include in a failed URL."""
    return re.sub(r"(?i)([?&]api_key=)[^&\\s]+", r"\\1[REDACTED]", str(error))


def load_splits_attempt(path: Path, now=None, cooldown_hours: float = 6.0):
    if not path.exists():
        return None, None
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
        attempted = _utc(meta.get("attempted_at_utc"))
        if attempted is None:
            return None, None
        current = now or datetime.now(timezone.utc)
        current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
        age = (current - attempted).total_seconds() / 3600.0
        if 0 <= age < cooldown_hours:
            return meta, age
        return None, age
    except Exception:
        return None, None


def save_splits_attempt(path: Path, now=None, status="OK", error=None):
    current = now or datetime.now(timezone.utc)
    current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "attempted_at_utc": current.isoformat(),
        "status": str(status),
    }
    if error:
        payload["error"] = sanitize_splits_error(error)[:240]
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def load_splits_cache(
    cache_path: Path,
    meta_path: Path,
    now=None,
    max_age_hours: float = 6.0,
    stale_max_age_hours: float = 168.0,
    expected_slate_date=None,
):
    """Load cached aggregate splits with explicit age; never relabel stale data fresh."""
    if not cache_path.exists() or not meta_path.exists():
        return None, "MISSING", None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        fetched = _utc(meta.get("fetched_at_utc"))
        if (not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload)
                or fetched is None):
            return None, "INVALID", None
        current = now or datetime.now(timezone.utc)
        current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
        age = (current - fetched).total_seconds() / 3600.0
        if expected_slate_date is not None:
            cached_slate_date = str(meta.get("slate_date") or "")
            expected = str(expected_slate_date)
            if cached_slate_date != expected:
                return None, "SLATE_DATE_MISMATCH", age
        if age < 0:
            return None, "FUTURE_TIMESTAMP", age
        if age <= max_age_hours:
            return payload, "FRESH", age
        if age <= stale_max_age_hours:
            return payload, "STALE", age
        return None, "EXPIRED", age
    except Exception:
        return None, "INVALID", None


def save_splits_cache(cache_path: Path, meta_path: Path, payload: list[dict], now=None, slate_date=None):
    current = now or datetime.now(timezone.utc)
    current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    meta_path.write_text(json.dumps({
        "fetched_at_utc": current.isoformat(),
        "source": "Playbook API aggregate splits",
        "rows": len(payload),
        "slate_date": str(slate_date) if slate_date is not None else None,
    }, indent=2), encoding="utf-8")

"""Playbook aggregate betting splits only (free tier)."""
from datetime import datetime, timezone
from pathlib import Path
import json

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


def load_splits_cache(
    cache_path: Path,
    meta_path: Path,
    now=None,
    max_age_hours: float = 6.0,
    stale_max_age_hours: float = 168.0,
):
    """Load cached aggregate splits with explicit age; never relabel stale data fresh."""
    if not cache_path.exists() or not meta_path.exists():
        return None, "MISSING", None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        fetched = _utc(meta.get("fetched_at_utc"))
        if not isinstance(payload, list) or fetched is None:
            return None, "INVALID", None
        current = now or datetime.now(timezone.utc)
        current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
        age = (current - fetched).total_seconds() / 3600.0
        if age < 0:
            return None, "FUTURE_TIMESTAMP", age
        if age <= max_age_hours:
            return payload, "FRESH", age
        if age <= stale_max_age_hours:
            return payload, "STALE", age
        return None, "EXPIRED", age
    except Exception:
        return None, "INVALID", None


def save_splits_cache(cache_path: Path, meta_path: Path, payload: list[dict], now=None):
    current = now or datetime.now(timezone.utc)
    current = current.replace(tzinfo=timezone.utc) if current.tzinfo is None else current.astimezone(timezone.utc)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    meta_path.write_text(json.dumps({
        "fetched_at_utc": current.isoformat(),
        "source": "Playbook API aggregate splits",
        "rows": len(payload),
    }, indent=2), encoding="utf-8")

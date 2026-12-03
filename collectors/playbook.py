"""Playbook public splits and optional paid large-wager feed."""
from .http import get_json

BASE = "https://api.playbook-api.com/v1"

def _call(path: str, api_key: str, params: dict | None = None):
    if not api_key:
        return {}
    headers = {"x-api-key": api_key}
    query = dict(params or {})
    query["league"] = "NCAAB"
    return get_json(f"{BASE}/{path}", params=query, headers=headers)

def fetch_splits(api_key: str) -> list[dict]:
    payload = _call("splits", api_key)
    return payload.get("data", []) if isinstance(payload, dict) else []

def fetch_lines(api_key: str) -> list[dict]:
    payload = _call("lines", api_key)
    return payload.get("data", []) if isinstance(payload, dict) else []

def fetch_large_wagers(api_key: str, minimum_usd: int = 1000) -> list[dict]:
    if not api_key:
        return []
    payload = _call("large-wagers", api_key, {"min": minimum_usd, "phase": "pregame", "limit": 500})
    return payload.get("data", []) if isinstance(payload, dict) else []

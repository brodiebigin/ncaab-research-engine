"""Playbook public splits and optional paid large-wager feed."""
from .http import get_json

BASE = "https://api.playbook-api.com/v1"

def _call(path: str, api_key: str, params: dict | None = None):
    if not api_key:
        return {}
    query = dict(params or {})
    query["league"] = "NCAAB"
    query["api_key"] = api_key
    headers = {"x-api-key": api_key, "X-Token": api_key, "Authorization": api_key}
    return get_json(f"{BASE}/{path}", params=query, headers=headers)

def fetch_splits(api_key: str) -> list[dict]:
    payload = _call("splits", api_key)
    return payload.get("data", []) if isinstance(payload, dict) else []

def fetch_large_wagers(api_key: str, minimum_usd: int = 1000) -> list[dict]:
    payload = _call("large-wagers", api_key, {"min": minimum_usd, "kind": "main", "limit": 500})
    return payload.get("data", []) if isinstance(payload, dict) else []

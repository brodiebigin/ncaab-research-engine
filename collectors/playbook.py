"""Playbook aggregate betting splits only (free tier)."""
from .http import get_json

BASE = "https://api.playbook-api.com/v1"

def fetch_splits(api_key: str) -> list[dict]:
    if not api_key:
        return []
    headers = {"x-api-key": api_key, "X-Token": api_key, "Authorization": api_key}
    payload = get_json(f"{BASE}/splits", params={"league": "NCAAB", "api_key": api_key}, headers=headers)
    return payload.get("data", []) if isinstance(payload, dict) else []

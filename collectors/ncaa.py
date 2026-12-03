"""Public NCAA scoreboard/schedule feed (third-party proxy of ncaa.com)."""
from datetime import date
from .http import get_json

BASE = "https://ncaa-api.henrygd.me"

def fetch_month(year: int, month: int) -> dict:
    return get_json(f"{BASE}/schedule/basketball-men/d1/{year}/{month:02d}")

def _find_game_lists(obj):
    found = []
    if isinstance(obj, list):
        if obj and any(isinstance(x, dict) and any(k in x for k in ("home", "homeTeam", "away", "awayTeam")) for x in obj):
            found.append(obj)
        for value in obj:
            found.extend(_find_game_lists(value))
    elif isinstance(obj, dict):
        for key, value in obj.items():
            if key.lower() in ("games", "game", "events", "data") and isinstance(value, list):
                found.extend(_find_game_lists(value))
            else:
                found.extend(_find_game_lists(value))
    return found

def normalize_month(payload: dict) -> list[dict]:
    candidates = _find_game_lists(payload)
    if not candidates:
        return []
    raw = max(candidates, key=len)
    rows = []
    for g in raw:
        if not isinstance(g, dict):
            continue
        home = g.get("home") or g.get("homeTeam") or g.get("home_team") or {}
        away = g.get("away") or g.get("awayTeam") or g.get("away_team") or {}
        def name(v):
            return v if isinstance(v, str) else (v.get("name") or v.get("names", {}).get("short") or v.get("team", {}).get("name") or "")
        h, a = name(home), name(away)
        if not h or not a:
            continue
        rows.append({
            "game_id": g.get("gameID") or g.get("gameId") or g.get("id"),
            "date": g.get("startDate") or g.get("date") or g.get("startTime"),
            "tip_time": g.get("startTime") or g.get("start_time"),
            "home_team": h, "away_team": a,
            "venue": g.get("venue") or g.get("location"),
            "neutral_site": g.get("neutralSite") or g.get("neutral_site"),
            "status": g.get("gameState") or g.get("status"),
            "home_score": (home.get("score") if isinstance(home, dict) else None),
            "away_score": (away.get("score") if isinstance(away, dict) else None),
            "source": "NCAA.com via ncaa-api.henrygd.me",
        })
    return rows

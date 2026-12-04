"""NCAA D-I men's scoreboard collector via the public NCAA API proxy."""
from .http import get_json

BASE = "https://ncaa-api.henrygd.me"

def fetch_day(year: int, month: int, day: int) -> dict:
    return get_json(f"{BASE}/scoreboard/basketball-men/d1/{year}/{month:02d}/{day:02d}/all-conf")

def normalize_scoreboard(payload: dict) -> list[dict]:
    rows = []
    for item in payload.get("games", []) if isinstance(payload, dict) else []:
        g = item.get("game", item) if isinstance(item, dict) else {}
        if not isinstance(g, dict):
            continue
        home = g.get("home") or g.get("homeTeam") or {}
        away = g.get("away") or g.get("awayTeam") or {}
        def name(v):
            if isinstance(v, str):
                return v
            names = v.get("names") or {}
            return v.get("name") or names.get("full") or names.get("short") or v.get("team", {}).get("name") or ""
        home_name, away_name = name(home), name(away)
        if not home_name or not away_name:
            continue
        rows.append({
            "game_id": g.get("gameID") or g.get("gameId") or g.get("id"),
            "date": g.get("startDate") or g.get("date") or g.get("startTime"),
            "tip_time": g.get("startTime") or g.get("start_time"),
            "home_team": home_name, "away_team": away_name,
            "venue": g.get("venue") or g.get("location"),
            "neutral_site": (g.get("neutralSite") if g.get("neutralSite") is not None else g.get("neutral_site")),
            "status": g.get("gameState") or g.get("status") or g.get("currentPeriod"),
            "home_score": home.get("score") if isinstance(home, dict) else None,
            "away_score": away.get("score") if isinstance(away, dict) else None,
            "source": "NCAA.com scoreboard via ncaa-api.henrygd.me",
        })
    return rows

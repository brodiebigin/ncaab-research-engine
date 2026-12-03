"""HoopsAPI NCAAB odds collector. Requires HOOPSAPI_API_KEY."""
from .http import get_json

BASE = "https://hoopsapi.com/api/v1"

def fetch_games(api_key: str) -> list[dict]:
    if not api_key:
        return []
    payload = get_json(
        f"{BASE}/games",
        params={"competition": "NCAA"},
        headers={"Authorization": f"Bearer {api_key}"},
    )
    return payload.get("games", []) if isinstance(payload, dict) else []

def normalize_odds(games: list[dict]) -> list[dict]:
    rows = []
    for game in games:
        for period, books in (game.get("periods") or {}).items():
            if not isinstance(books, dict):
                continue
            for book, markets in books.items():
                if not isinstance(markets, dict):
                    continue
                for market, values in markets.items():
                    if not isinstance(values, dict):
                        continue
                    base = {
                        "game_id": game.get("game_id"),
                        "date": game.get("start_time"),
                        "home_team": game.get("home"),
                        "away_team": game.get("away"),
                        "book": book,
                        "period": period,
                        "market": market,
                        "captured_at": (game.get("providers") or {}).get(book, {}).get("captured_at"),
                        "source": "HoopsAPI",
                        "odds_format": "decimal",
                    }
                    if market == "moneyline":
                        for side in ("home", "away"):
                            if values.get(side) is not None:
                                rows.append({**base, "side": side, "line": None, "odds": values[side]})
                    elif market == "spread":
                        for side in ("home", "away"):
                            if values.get(side) is not None:
                                rows.append({**base, "side": side, "line": values.get("line"), "odds": values[side]})
                    elif market in ("total", "team_total_home", "team_total_away"):
                        for side in ("over", "under"):
                            if values.get(side) is not None:
                                rows.append({**base, "side": side, "line": values.get("line"), "odds": values[side]})
    return rows

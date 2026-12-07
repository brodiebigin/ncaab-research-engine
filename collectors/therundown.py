"""TheRundown free-tier NCAAB odds collector.

Uses only the free pregame main-line markets: moneyline, spread and total.
The provider's five-minute delay and per-price update timestamps are preserved.
"""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from collectors.http import get_json
from collectors.hoopsapi import filter_odds_rows_to_date
from models.projection import _norm_team

BASE = "https://therundown.io/api/v2"
SPORT_ID = 5
MARKET_IDS = (1, 2, 3)
AFFILIATES = {
    "19": "DraftKings",
    "22": "BetMGM",
    "23": "FanDuel",
}


def _event_teams(event):
    teams = event.get("teams") or []
    home = next((team.get("name") for team in teams if team.get("is_home")), None)
    away = next((team.get("name") for team in teams if team.get("is_away")), None)
    if not home or not away:
        home = event.get("home_team") or event.get("home")
        away = event.get("away_team") or event.get("away")
    return home, away


def normalize_events(events):
    """Normalize V2 events/markets/participants/lines/prices to engine quote rows."""
    rows = []
    for event in events or []:
        home, away = _event_teams(event)
        if not home or not away:
            continue
        event_date = event.get("event_date") or event.get("start_time")
        if not event_date:
            continue
        game_id = event.get("event_id") or event.get("id")
        for market in event.get("markets") or []:
            try:
                market_id = int(market.get("market_id", market.get("id")))
            except (TypeError, ValueError):
                continue
            if market_id not in MARKET_IDS:
                continue
            market_name = {
                1: "moneyline",
                2: "spread",
                3: "total",
            }[market_id]
            for participant in market.get("participants") or []:
                participant_name = str(participant.get("name") or "").strip()
                participant_norm = _norm_team(participant_name)
                if market_id in (1, 2):
                    side = (
                        "home" if participant_norm == _norm_team(home)
                        else "away" if participant_norm == _norm_team(away)
                        else None
                    )
                    if side is None:
                        continue
                else:
                    participant_lower = participant_name.lower()
                    side = (
                        "over" if participant_lower == "over"
                        else "under" if participant_lower == "under"
                        else None
                    )
                    if side is None:
                        continue
                for line in participant.get("lines") or []:
                    line_value = line.get("value")
                    prices = line.get("prices") or {}
                    for affiliate_id, price_data in prices.items():
                        if not isinstance(price_data, dict):
                            continue
                        price = price_data.get("price")
                        updated_at = price_data.get("updated_at")
                        if price is None or not updated_at:
                            continue
                        row = {
                            "game_id": game_id,
                            "date": event_date,
                            "home_team": home,
                            "away_team": away,
                            "book": AFFILIATES.get(str(affiliate_id), f"TheRundown affiliate {affiliate_id}"),
                            "period": "ft",
                            "market": market_name,
                            "side": side,
                            "line": line_value if market_name != "moneyline" else None,
                            "odds": price,
                            "captured_at": updated_at,
                            "observed_at": "",
                            "source": "TheRundown",
                            "odds_format": "american",
                        }
                        if market_name == "spread":
                            row["line_convention"] = "selected_side"
                            row["line_type"] = "main"
                            row["is_alternate_line"] = False
                        elif market_name == "total":
                            row["line_type"] = "main"
                            row["is_alternate_line"] = False
                        rows.append(row)
    return rows


def fetch_odds(api_key, target_date, timezone_name="America/New_York"):
    """Fetch free-tier NCAAB main lines for one Eastern slate date."""
    if not api_key:
        return [], {"status": "MISSING_KEY", "source": "TheRundown"}
    zone = ZoneInfo(timezone_name)
    local_midday = datetime.combine(target_date, time(12, 0), tzinfo=zone)
    offset_minutes = -int(local_midday.utcoffset().total_seconds() / 60)
    try:
        payload = get_json(
            f"{BASE}/sports/{SPORT_ID}/events/{target_date.isoformat()}",
            params={
                "offset": offset_minutes,
                "market_ids": ",".join(str(value) for value in MARKET_IDS),
                "affiliate_ids": ",".join(AFFILIATES),
                "main_line": "true",
                "hide_closed": "true",
            },
            headers={"X-TheRundown-Key": api_key},
        )
    except Exception as exc:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        detail = f"HTTP {status_code}" if status_code else "request failed"
        return [], {
            "status": "RATE_LIMITED" if status_code == 429 else "ERROR",
            "source": "TheRundown",
            "detail": detail,
        }
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        return [], {"status": "INVALID_PAYLOAD", "source": "TheRundown"}
    rows = filter_odds_rows_to_date(
        normalize_events(payload["events"]), target_date, timezone_name
    )
    return rows, {
        "status": "OK" if rows else "EMPTY",
        "source": "TheRundown",
        "events_returned": len(payload["events"]),
        "quote_rows": len(rows),
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "data_delay_minutes": 5,
        "books_requested": ",".join(AFFILIATES.values()),
        "markets_requested": "moneyline,spread,total",
    }

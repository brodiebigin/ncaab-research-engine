"""The Odds API NCAAB fallback collector.

Requires THE_ODDS_API_KEY. Quotes retain bookmaker market update timestamps;
the collector never labels request time as provider quote time.
"""
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from collectors.http import get_json

BASE = "https://api.the-odds-api.com/v4"
SPORT = "basketball_ncaab"
MARKETS = ("h2h", "spreads", "totals")


def _iso_utc(value):
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError):
        return ""


def normalize_events(events):
    """Normalize The Odds API events to the engine's existing quote schema."""
    rows = []
    for event in events or []:
        home = event.get("home_team")
        away = event.get("away_team")
        if not home or not away:
            continue
        event_date = _iso_utc(event.get("commence_time"))
        for bookmaker in event.get("bookmakers") or []:
            book = bookmaker.get("title") or bookmaker.get("key") or ""
            for market in bookmaker.get("markets") or []:
                market_key = market.get("key")
                captured_at = _iso_utc(market.get("last_update"))
                outcomes = market.get("outcomes") or []
                base = {
                    "game_id": event.get("id"), "date": event_date,
                    "home_team": home, "away_team": away, "book": book,
                    "period": "ft", "captured_at": captured_at, "observed_at": "",
                    "source": "The Odds API", "odds_format": "american",
                }
                if market_key == "h2h":
                    for outcome in outcomes:
                        name = outcome.get("name")
                        side = "home" if name == home else "away" if name == away else None
                        if side and outcome.get("price") is not None:
                            rows.append({**base, "market": "moneyline", "side": side,
                                         "line": None, "odds": outcome["price"]})
                elif market_key == "spreads":
                    for outcome in outcomes:
                        name = outcome.get("name")
                        side = "home" if name == home else "away" if name == away else None
                        if side and outcome.get("price") is not None and outcome.get("point") is not None:
                            rows.append({**base, "market": "spread", "side": side,
                                         "line": outcome["point"], "odds": outcome["price"],
                                         "line_convention": "selected_side"})
                elif market_key == "totals":
                    for outcome in outcomes:
                        name = str(outcome.get("name") or "").strip().lower()
                        side = "over" if name == "over" else "under" if name == "under" else None
                        if side and outcome.get("price") is not None and outcome.get("point") is not None:
                            rows.append({**base, "market": "total", "side": side,
                                         "line": outcome["point"], "odds": outcome["price"]})
    return rows


def fetch_odds(api_key, target_date, timezone_name="America/New_York"):
    """Fetch US full-game NCAAB odds for one local slate date."""
    if not api_key:
        return [], {"status": "MISSING_KEY", "source": "The Odds API"}
    zone = ZoneInfo(timezone_name)
    start = datetime.combine(target_date, time.min, tzinfo=zone)
    end = datetime.combine(target_date, time.max, tzinfo=zone)
    try:
        payload = get_json(
            f"{BASE}/sports/{SPORT}/odds",
            params={
                "apiKey": api_key, "regions": "us", "markets": ",".join(MARKETS),
                "oddsFormat": "american", "dateFormat": "iso",
                "commenceTimeFrom": start.astimezone(timezone.utc).isoformat(),
                "commenceTimeTo": end.astimezone(timezone.utc).isoformat(),
            },
        )
    except Exception as exc:
        # HTTP client exceptions include the complete request URL, including
        # apiKey query parameters. Never propagate that URL into report metadata.
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        if status_code:
            raise RuntimeError(
                f"The Odds API request failed with HTTP {status_code}; "
                "request URL and credentials were redacted."
            ) from None
        raise RuntimeError(
            "The Odds API request failed; request URL and credentials were redacted."
        ) from None
    if not isinstance(payload, list):
        raise ValueError("The Odds API returned a non-list event payload")
    rows = normalize_events(payload)
    return rows, {
        "status": "OK" if rows else "EMPTY", "source": "The Odds API",
        "fetched_at_utc": datetime.now(timezone.utc).isoformat(),
        "events_returned": len(payload), "quote_rows": len(rows),
    }

"""Independent public ESPN scoreboard cross-check for men's Division I basketball."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from collectors.http import get_json

URLS = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard",
    "https://site.web.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard",
)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def fetch_scoreboard(year: int, month: int, day: int):
    date_value = f"{year}{month:02d}{day:02d}"
    last_error = None
    best_payload = None
    best_count = -1
    # Compare both public hosts and both documented query shapes. The first
    # successful response can be a short featured slate, not the full schedule.
    for url in URLS:
        for params in ({"dates": date_value, "groups": 50, "limit": 500},
                       {"dates": date_value, "limit": 500}):
            try:
                payload = get_json(url, params=params, headers=HEADERS)
                count = len(payload.get("events", [])) if isinstance(payload, dict) else 0
                if count > best_count:
                    best_payload, best_count = payload, count
            except Exception as exc:
                last_error = exc
    if best_payload is not None:
        return best_payload
    raise RuntimeError(f"All ESPN scoreboard endpoints failed: {last_error}")


def normalize_espn_scoreboard(payload):
    rows = []
    for event in payload.get("events", []) if isinstance(payload, dict) else []:
        competitions = event.get("competitions") or []
        if not competitions:
            continue
        competition = competitions[0]
        competitors = competition.get("competitors") or []
        home = next((x for x in competitors if x.get("homeAway") == "home"), {})
        away = next((x for x in competitors if x.get("homeAway") == "away"), {})
        hteam, ateam = home.get("team") or {}, away.get("team") or {}
        if not (hteam.get("shortDisplayName") or hteam.get("displayName")) or not (ateam.get("shortDisplayName") or ateam.get("displayName")):
            continue
        status = (event.get("status") or {}).get("type") or {}
        venue = competition.get("venue") or {}
        raw_date = event.get("date")
        try:
            parsed_date = datetime.fromisoformat(str(raw_date).replace("Z", "+00:00"))
            if parsed_date.tzinfo is None:
                parsed_date = parsed_date.replace(tzinfo=timezone.utc)
            local_date = parsed_date.astimezone(ZoneInfo("America/New_York"))
            event_date = local_date.date().isoformat()
            tip_time = local_date.strftime("%I:%M %p ET").lstrip("0")
        except (TypeError, ValueError, OverflowError):
            event_date, tip_time = raw_date, raw_date
        rows.append({
            "espn_event_id": event.get("id"),
            "date": event_date,
            "tip_time": tip_time,
            "home_team": hteam.get("shortDisplayName") or hteam.get("displayName"),
            "away_team": ateam.get("shortDisplayName") or ateam.get("displayName"),
            "home_team_espn_id": hteam.get("id"),
            "away_team_espn_id": ateam.get("id"),
            "home_score": home.get("score"),
            "away_score": away.get("score"),
            "status": status.get("name") or status.get("detail"),
            "neutral_site": competition.get("neutralSite"),
            "venue": venue.get("fullName"),
            "venue_id": venue.get("id"),
            "venue_city": (venue.get("address") or {}).get("city"),
            "venue_state": (venue.get("address") or {}).get("state"),
            "venue_country": (venue.get("address") or {}).get("country"),
            "source": "ESPN public scoreboard",
        })
    return rows



def is_complete_schedule_crosscheck(primary_count: int, secondary_count: int, coverage_ratio: float = 0.75) -> bool:
    """Require meaningful secondary coverage before allowing it to add games."""
    if secondary_count <= 0:
        return False
    if primary_count <= 0:
        return secondary_count >= 3
    required = max(1, int(primary_count * coverage_ratio + 0.999999))
    return secondary_count >= required

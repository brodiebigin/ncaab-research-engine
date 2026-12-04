"""Free public ESPN men's college basketball injury feed.

ESPN MBB injury coverage is sparse. An empty response means no injuries were
listed by this endpoint, not that every player is confirmed available.
"""
from datetime import datetime, timezone

from datetime import datetime, timezone

from collectors.http import get_json

URLS = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries",
    "https://site.web.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/injuries",
)
URL = URLS[0]
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
    "Accept": "application/json,text/plain,*/*",
}


def _label(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return value.get("displayName") or value.get("fullName") or value.get("name") or value.get("shortName") or ""
    return ""


def fetch_injuries():
    payload = None
    selected_url = ""
    last_error = None
    for url in URLS:
        try:
            payload = get_json(url, headers=HEADERS)
            selected_url = url
            break
        except Exception as exc:
            last_error = exc
    if payload is None:
        raise RuntimeError(f"All ESPN injury endpoints failed: {last_error}")
    if not isinstance(payload, dict):
        raise ValueError("ESPN injury endpoint returned a non-object response")
    entries = payload.get("injuries") or []
    if not isinstance(entries, list):
        raise ValueError("ESPN injury endpoint returned an unexpected injuries field")
    fetched_at = datetime.now(timezone.utc).isoformat()
    fetched_at = datetime.now(timezone.utc).isoformat()
    rows = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        athlete = item.get("athlete") or item.get("player") or {}
        team = item.get("team") or {}
        rows.append({
            "team": _label(team),
            "team_id": str(team.get("id")) if isinstance(team, dict) and team.get("id") is not None else "",
            "player": _label(athlete),
            "athlete_id": str(athlete.get("id")) if isinstance(athlete, dict) and athlete.get("id") is not None else "",
            "status": item.get("status") or item.get("availability") or "",
            "injury_type": item.get("type") or item.get("injuryType") or "",
            "date": item.get("date") or item.get("updated") or "",
            "details": item.get("longComment") or item.get("shortComment") or item.get("details") or "",
            "source": "ESPN public men's college basketball injury feed",
            "source_url": selected_url or URL,
            "fetched_at_utc": fetched_at,
            "source_class": "SECONDARY_AGGREGATOR_REPORT",
            "availability_confirmation": "NOT_CONFIRMED",
            "confirmed_available": False,
        })
    return rows, payload

"""Free public ESPN season-range scoreboard collector.

Fetches bounded date windows to avoid scoreboard response truncation. Public
responses are cached by the daily orchestrator; no API key or paid feed.
"""
from datetime import timedelta

from collectors.http import get_json
from .espn_scoreboard import URLS, HEADERS


def fetch_season_scoreboard(start_date, end_date):
    events = {}
    errors = []
    window_start = start_date
    while window_start <= end_date:
        window_end = min(window_start + timedelta(days=13), end_date)
        dates = f"{window_start:%Y%m%d}-{window_end:%Y%m%d}"
        params = {"dates": dates, "groups": 50, "limit": 1000}
        payload = None
        for url in URLS:
            try:
                candidate = get_json(url, params=params, headers=HEADERS)
                if isinstance(candidate, dict) and isinstance(candidate.get("events"), list):
                    payload = candidate
                    break
            except Exception as exc:
                errors.append(str(exc))
        if payload is None:
            raise RuntimeError("ESPN season-range scoreboard unavailable: " + "; ".join(errors))
        for event in payload.get("events", []):
            event_id = str(event.get("id") or "")
            if event_id:
                events[event_id] = event
        window_start = window_end + timedelta(days=1)
    if not events:
        raise RuntimeError("ESPN season-range scoreboard returned no events")
    return {"events": list(events.values()), "source": "ESPN public scoreboard date-range archive"}

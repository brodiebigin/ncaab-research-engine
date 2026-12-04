"""Free public ESPN season-range scoreboard collector.

Uses the public scoreboard endpoint's date-range query so the research layer can
compare current-season completed matchups without relying only on yesterday's
local archive. Responses are cached by the orchestrator.
"""
from collectors.http import get_json
from .espn_scoreboard import URLS, HEADERS


def fetch_season_scoreboard(start_date, end_date):
    start = start_date.strftime("%Y%m%d")
    end = end_date.strftime("%Y%m%d")
    params = {"dates": f"{start}-{end}", "groups": 50, "limit": 1000}
    payloads = []
    errors = []
    for url in URLS:
        try:
            payload = get_json(url, params=params, headers=HEADERS)
            if isinstance(payload, dict) and isinstance(payload.get("events"), list):
                payloads.append(payload)
        except Exception as exc:
            errors.append(str(exc))
    if not payloads:
        raise RuntimeError("ESPN season-range scoreboard unavailable: " + "; ".join(errors))
    return max(payloads, key=lambda item: len(item.get("events", [])))

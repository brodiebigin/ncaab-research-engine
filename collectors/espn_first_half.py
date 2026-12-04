"""Fetch and normalize ESPN first-half scores for leakage-safe market grading.

This collector is deliberately separate from full-game scoreboard normalization.
It only accepts explicit first- and second-period line scores from a completed
ESPN competition; it never estimates halftime scores from final scores.
"""
from __future__ import annotations

import math
from collectors.http import get_json

SUMMARY_URL = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/"
    "mens-college-basketball/summary"
)


def fetch_event_summary(event_id: str) -> dict:
    """Fetch the public ESPN event summary for a numeric event identifier."""
    event = str(event_id or "").strip()
    if not event or not event.isdigit():
        raise ValueError("ESPN event ID must be a non-empty numeric string")
    payload = get_json(SUMMARY_URL, params={"event": event})
    if not isinstance(payload, dict):
        raise ValueError("ESPN event summary response must be an object")
    return payload


def _score(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number) or number < 0 or not number.is_integer():
        return None
    return int(number)


def extract_first_half_scores(payload: dict) -> dict | None:
    """Return explicit first-half scores, or None when ESPN data is incomplete.

    ESPN's summary header exposes competition competitors and per-period
    line scores. First half is the sum of periods 1 and 2. We require both
    periods for both teams and a completed event to avoid partial/live scores.
    """
    if not isinstance(payload, dict):
        return None
    # ESPN's event-summary shape nests competitions under header; the
    # scoreboard shape puts competitions and status directly on each event.
    header = payload.get("header") or {}
    competitions = header.get("competitions") or payload.get("competitions") or []
    if not competitions:
        return None
    competition = competitions[0]
    status_container = competition.get("status") or payload.get("status") or {}
    status = status_container.get("type") or status_container
    if not status.get("completed"):
        return None

    competitors = competition.get("competitors") or []
    if len(competitors) < 2:
        return None

    result = {}
    for competitor in competitors:
        home_away = competitor.get("homeAway")
        if home_away not in ("home", "away") or home_away in result:
            return None
        team = competitor.get("team") or {}
        periods = {}
        for segment in competitor.get("linescores") or []:
            raw_period = segment.get("period")
            try:
                period = int(raw_period)
            except (TypeError, ValueError, OverflowError):
                period = None
            if period in (1, 2):
                value = _score(segment.get("value", segment.get("displayValue")))
                if value is None or period in periods:
                    return None
                periods[period] = value
        if set(periods) != {1, 2}:
            return None
        result[home_away] = {
            "team_id": team.get("id"),
            "team": team.get("displayName") or team.get("shortDisplayName"),
            "first_half_score": periods[1] + periods[2],
        }

    if set(result) != {"home", "away"}:
        return None
    return {
        "event_id": str((header.get("id") or payload.get("id") or competition.get("id") or "")).strip() or None,
        "home_team_id": result["home"]["team_id"],
        "away_team_id": result["away"]["team_id"],
        "home_team": result["home"]["team"],
        "away_team": result["away"]["team"],
        "home_first_half_score": result["home"]["first_half_score"],
        "away_first_half_score": result["away"]["first_half_score"],
        "source": "ESPN public event summary period 1+2 line scores",
    }



def extract_first_half_scores_from_scoreboard(payload: dict) -> list[dict]:
    """Normalize completed scoreboard events with explicit periods 1 and 2.

    This uses the scoreboard's embedded competitor line scores when present,
    avoiding one summary request per event. Missing period scores are skipped.
    """
    if not isinstance(payload, dict):
        return []
    rows = []
    for event in payload.get("events") or []:
        result = extract_first_half_scores(event)
        if result is None:
            continue
        result["date"] = event.get("date")
        result["source"] = "ESPN public scoreboard competitor period line scores"
        rows.append(result)
    return rows

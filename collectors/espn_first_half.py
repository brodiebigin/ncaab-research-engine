"""Fetch and normalize ESPN first-half scores for leakage-safe market grading.

This collector is deliberately separate from full-game scoreboard normalization.
It only accepts explicit first- and second-period line scores from a completed
ESPN competition; it never estimates halftime scores from final scores.
"""
from __future__ import annotations

import math
import csv
from pathlib import Path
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
    if isinstance(value, bool):
        return None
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
    line scores. In NCAA basketball, period 1 is the first half and period 2
    is the second half. We require both periods for both teams and a completed
    event, but use period 1 alone as the halftime score.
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
    if status.get("completed") is not True:
        return None

    competitors = competition.get("competitors") or []
    if len(competitors) != 2:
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
                raw_score = segment.get("value")
                if raw_score is None:
                    raw_score = segment.get("displayValue")
                value = _score(raw_score)
                if value is None or period in periods:
                    return None
                periods[period] = value
        if set(periods) != {1, 2}:
            return None
        result[home_away] = {
            "team_id": team.get("id"),
            "team": team.get("shortDisplayName") or team.get("displayName"),
            "first_half_score": periods[1],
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
        "source": "ESPN public scoreboard period 1 first-half line score",
        "score_basis": "ESPN_PERIOD_1_FIRST_HALF_ONLY",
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
        result["source"] = "ESPN public scoreboard period 1 first-half line score"
        rows.append(result)
    return rows


FIRST_HALF_ARCHIVE_FIELDS = (
    "event_id", "date", "home_team_id", "away_team_id", "home_team",
    "away_team", "home_first_half_score", "away_first_half_score",
    "source", "score_basis", "observed_at_utc",
)


def append_first_half_results(path, rows, observed_at_utc):
    """Append verified results idempotently; retain changed scores as new observations.

    A repeated event with identical first-half scores is ignored. If ESPN later
    corrects a score, the changed score pair is appended as a new observation
    rather than overwriting the prior record.
    """
    archive = Path(path)
    archive.parent.mkdir(parents=True, exist_ok=True)
    latest_by_event = {}
    existing_count = 0
    if archive.exists() and archive.stat().st_size:
        with archive.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                existing_count += 1
                event_id = str(row.get("event_id") or "").strip()
                if event_id:
                    latest_by_event[event_id] = (
                        str(row.get("home_first_half_score") or "").strip(),
                        str(row.get("away_first_half_score") or "").strip(),
                        str(row.get("home_team") or "").strip(),
                        str(row.get("away_team") or "").strip(),
                    )

    additions = []
    for source_row in rows or []:
        row = dict(source_row)
        event_id = str(row.get("event_id") or "").strip()
        home_score = _score(row.get("home_first_half_score"))
        away_score = _score(row.get("away_first_half_score"))
        if not event_id or home_score is None or away_score is None:
            continue
        score_signature = (
            str(home_score), str(away_score),
            str(row.get("home_team") or "").strip(),
            str(row.get("away_team") or "").strip(),
        )
        if latest_by_event.get(event_id) == score_signature:
            continue
        record = {field: row.get(field) for field in FIRST_HALF_ARCHIVE_FIELDS}
        record["event_id"] = event_id
        record["home_first_half_score"] = home_score
        record["away_first_half_score"] = away_score
        record["score_basis"] = "ESPN_PERIOD_1_FIRST_HALF_ONLY"
        record["observed_at_utc"] = observed_at_utc
        additions.append(record)
        latest_by_event[event_id] = score_signature

    write_header = not archive.exists() or archive.stat().st_size == 0
    if additions:
        with archive.open("a", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIRST_HALF_ARCHIVE_FIELDS)
            if write_header:
                writer.writeheader()
            writer.writerows(additions)
    return {
        "appended": len(additions),
        "total_observations": existing_count + len(additions),
    }

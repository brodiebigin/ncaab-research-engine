"""Historical ESPN venue/neutral-site metadata for leakage-safe schedule replay."""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from collectors.espn_scoreboard import fetch_scoreboard, normalize_espn_scoreboard
from models.projection import _norm_team

EASTERN = ZoneInfo("America/New_York")
VENUE_FIELDS = ("neutral_site", "venue", "venue_id", "venue_city", "venue_state", "venue_country")


def _date_key(value):
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return ""
    if getattr(parsed, "tzinfo", None) is not None:
        parsed = parsed.tz_convert(EASTERN)
    return parsed.date().isoformat()


def _pair_key(row):
    home = _norm_team(row.get("home_team", ""))
    away = _norm_team(row.get("away_team", ""))
    if not home or not away or home == away:
        return None
    return tuple(sorted((home, away)))


def _bool_or_none(value):
    if isinstance(value, bool):
        return value
    if value is None or pd.isna(value):
        return None
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y"}:
        return True
    if text in {"false", "0", "no", "n"}:
        return False
    return None


def _daily_pairs(rows):
    result = defaultdict(set)
    for row in rows:
        date_key = _date_key(row.get("date"))
        pair = _pair_key(row)
        if date_key and pair:
            result[date_key].add(pair)
    return result


def fetch_historical_espn_schedule(
    schedule_rows,
    cache_path: Path,
    now: datetime | None = None,
    fetcher=None,
    minimum_date_coverage: float = 0.75,
    max_dates: int | None = None,
):
    """Fetch only dates whose ESPN pair coverage is incomplete, then persist rows.

    The cache is keyed by Eastern date and unordered normalized team pair. A date
    is considered covered only when at least the configured share of canonical
    schedule matchups are present in ESPN's scoreboard. Failed/partial dates are
    retried on the next run rather than being marked complete.
    """
    fetcher = fetcher or fetch_scoreboard
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    schedule = list(schedule_rows or [])
    settled = [
        row for row in schedule
        if "final" in str(row.get("status", "")).lower()
        and _pair_key(row)
    ]
    schedule_pairs = _daily_pairs(settled)
    path = Path(cache_path)
    if path.exists():
        try:
            cached = pd.read_csv(path).to_dict("records")
        except Exception:
            cached = []
    else:
        cached = []
    cached_pairs = _daily_pairs(cached)
    expected_dates = sorted(schedule_pairs)
    missing_dates = []
    for date_key in expected_dates:
        expected = schedule_pairs[date_key]
        observed = cached_pairs.get(date_key, set())
        coverage = len(expected & observed) / len(expected) if expected else 1.0
        if coverage < minimum_date_coverage:
            missing_dates.append(date_key)
    if max_dates is not None:
        missing_dates = missing_dates[:max(0, int(max_dates))]

    errors = []
    fetched_rows = []
    for date_key in missing_dates:
        day = datetime.strptime(date_key, "%Y-%m-%d").date()
        try:
            payload = fetcher(day.year, day.month, day.day)
            rows = normalize_espn_scoreboard(payload)
            fetched_at = current.astimezone(timezone.utc).isoformat()
            for row in rows:
                item = dict(row)
                item["fetched_at_utc"] = fetched_at
                fetched_rows.append(item)
        except Exception as exc:
            errors.append({"date": date_key, "error": str(exc)[:180]})

    # Keep the latest row for each Eastern date + unordered matchup. This avoids
    # duplicating events when ESPN exposes alternate event IDs for one matchup.
    merged = {}
    for row in cached + fetched_rows:
        date_key = _date_key(row.get("date"))
        pair = _pair_key(row)
        if not date_key or not pair:
            continue
        key = (date_key, pair)
        previous = merged.get(key)
        fetched_at = str(row.get("fetched_at_utc", ""))
        previous_at = str(previous.get("fetched_at_utc", "")) if previous else ""
        if previous is None or fetched_at >= previous_at:
            merged[key] = dict(row)
    output = list(merged.values())
    if output:
        path.parent.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(output).sort_values(["date", "home_team", "away_team"]).to_csv(path, index=False)

    final_pairs = _daily_pairs(output)
    covered_dates = 0
    for date_key, expected in schedule_pairs.items():
        observed = final_pairs.get(date_key, set())
        coverage = len(expected & observed) / len(expected) if expected else 1.0
        if coverage >= minimum_date_coverage:
            covered_dates += 1
    return output, {
        "status": "OK" if covered_dates == len(expected_dates) and not errors else (
            "PARTIAL" if output else "ERROR"
        ),
        "expected_dates": len(expected_dates),
        "covered_dates": covered_dates,
        "dates_fetched": len(missing_dates),
        "fetch_errors": len(errors),
        "errors": errors[:10],
        "cached_rows": len(cached),
        "rows": len(output),
        "minimum_date_coverage": minimum_date_coverage,
    }


def enrich_schedule_with_espn_venue(schedule_rows, espn_rows):
    """Join historical neutral-site/venue fields on Eastern date + team pair."""
    by_key = defaultdict(list)
    for row in espn_rows or []:
        date_key = _date_key(row.get("date"))
        pair = _pair_key(row)
        if date_key and pair:
            by_key[(date_key, pair)].append(row)

    enriched = []
    matched = 0
    ambiguous = 0
    neutral_true = 0
    neutral_false = 0
    neutral_unknown = 0
    settled_games = 0
    reversed_orientation_games = 0
    for source in schedule_rows or []:
        row = dict(source)
        is_settled = "final" in str(row.get("status", "")).lower()
        if is_settled:
            settled_games += 1
        date_key = _date_key(row.get("date"))
        pair = _pair_key(row)
        matches = by_key.get((date_key, pair), []) if date_key and pair else []
        if len(matches) == 1:
            other = matches[0]
            if is_settled:
                matched += 1
            same_orientation = (
                _norm_team(row.get("home_team", "")) == _norm_team(other.get("home_team", ""))
                and _norm_team(row.get("away_team", "")) == _norm_team(other.get("away_team", ""))
            )
            reverse_orientation = (
                _norm_team(row.get("home_team", "")) == _norm_team(other.get("away_team", ""))
                and _norm_team(row.get("away_team", "")) == _norm_team(other.get("home_team", ""))
            )
            if reverse_orientation and not same_orientation:
                row["home_team"], row["away_team"] = row.get("away_team"), row.get("home_team")
                row["home_score"], row["away_score"] = row.get("away_score"), row.get("home_score")
                row["team_orientation_source"] = "ESPN historical scoreboard"
                if is_settled:
                    reversed_orientation_games += 1
            elif same_orientation:
                row["team_orientation_source"] = "ESPN historical scoreboard"
            else:
                row["team_orientation_source"] = "AMBIGUOUS_ESPN_ORIENTATION"
            for field in VENUE_FIELDS:
                value = other.get(field)
                if field == "neutral_site":
                    parsed = _bool_or_none(value)
                    row[field] = parsed
                elif value not in (None, "") and not pd.isna(value):
                    row[field] = value
            row["venue_metadata_source"] = "ESPN historical scoreboard"
        elif len(matches) > 1:
            if is_settled:
                ambiguous += 1
            row["venue_metadata_source"] = "AMBIGUOUS_ESPN_MATCH"
        else:
            row["venue_metadata_source"] = row.get("venue_metadata_source") or "UNAVAILABLE"
        if is_settled:
            neutral = _bool_or_none(row.get("neutral_site"))
            if neutral is True:
                neutral_true += 1
            elif neutral is False:
                neutral_false += 1
            else:
                neutral_unknown += 1
        enriched.append(row)
    summary = {
        "games": settled_games,
        "schedule_rows_total": len(enriched),
        "espn_match_games": matched,
        "ambiguous_games": ambiguous,
        "reversed_orientation_games": reversed_orientation_games,
        "neutral_site_true": neutral_true,
        "neutral_site_false": neutral_false,
        "neutral_site_unknown": neutral_unknown,
        "venue_source": "ESPN historical scoreboard",
    }
    return enriched, summary

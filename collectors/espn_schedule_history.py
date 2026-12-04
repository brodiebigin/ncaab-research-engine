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


def _local_tip_datetime(row):
    """Parse the schedule's Eastern-local date and displayed ET tip time."""
    date_key = _date_key(row.get("date"))
    tip = str(row.get("tip_time", "")).strip().upper().replace(" ET", "")
    if not date_key or not tip or tip in {"TBD", "TBA", "UNKNOWN"}:
        return None
    try:
        day = datetime.strptime(date_key, "%Y-%m-%d").date()
        clock = datetime.strptime(tip, "%I:%M %p").time()
        return datetime.combine(day, clock)
    except (TypeError, ValueError):
        return None


def _match_schedule_to_espn(schedule_rows, espn_rows, rollover_tolerance_hours=2.0):
    """Match exact date/pair first, then allow a near-midnight adjacent-date match."""
    by_pair = defaultdict(list)
    for espn_row in espn_rows or []:
        pair = _pair_key(espn_row)
        if pair:
            by_pair[pair].append(espn_row)

    matches = {}
    ambiguous = set()
    tolerance_seconds = float(rollover_tolerance_hours) * 3600
    for index, schedule_row in enumerate(schedule_rows or []):
        pair = _pair_key(schedule_row)
        date_key = _date_key(schedule_row.get("date"))
        candidates = by_pair.get(pair, []) if pair and date_key else []
        if not candidates:
            continue
        exact = [row for row in candidates if _date_key(row.get("date")) == date_key]
        if len(exact) == 1:
            matches[index] = exact[0]
            continue
        target_tip = _local_tip_datetime(schedule_row)
        if exact:
            candidates = exact
        elif target_tip is None:
            continue
        else:
            candidates = [
                row for row in candidates
                if _local_tip_datetime(row) is not None
                and abs((_local_tip_datetime(row) - target_tip).total_seconds()) <= tolerance_seconds
            ]
        if not candidates:
            continue
        if len(candidates) == 1:
            matches[index] = candidates[0]
            continue
        if target_tip is None:
            ambiguous.add(index)
            continue
        ranked = sorted(
            (
                abs((_local_tip_datetime(candidate) - target_tip).total_seconds()),
                candidate_index,
                candidate,
            )
            for candidate_index, candidate in enumerate(candidates)
            if _local_tip_datetime(candidate) is not None
        )
        if not ranked or ranked[0][0] > tolerance_seconds:
            continue
        if len(ranked) > 1 and ranked[0][0] == ranked[1][0]:
            ambiguous.add(index)
            continue
        matches[index] = ranked[0][2]
    return matches, ambiguous


def _coverage_by_date(schedule_rows, espn_rows):
    matches, ambiguous = _match_schedule_to_espn(schedule_rows, espn_rows)
    coverage = defaultdict(lambda: {"expected": 0, "matched": 0, "ambiguous": 0})
    for index, row in enumerate(schedule_rows or []):
        date_key = _date_key(row.get("date"))
        if not date_key:
            continue
        coverage[date_key]["expected"] += 1
        if index in matches:
            coverage[date_key]["matched"] += 1
        elif index in ambiguous:
            coverage[date_key]["ambiguous"] += 1
    return coverage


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
    path = Path(cache_path)
    if path.exists():
        try:
            cached = pd.read_csv(path).to_dict("records")
        except Exception:
            cached = []
    else:
        cached = []
    cached_coverage = _coverage_by_date(settled, cached)
    expected_dates = sorted(cached_coverage)
    missing_dates = []
    for date_key in expected_dates:
        metrics = cached_coverage[date_key]
        coverage = metrics["matched"] / metrics["expected"] if metrics["expected"] else 1.0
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

    final_coverage = _coverage_by_date(settled, output)
    covered_dates = 0
    for date_key, metrics in final_coverage.items():
        coverage = metrics["matched"] / metrics["expected"] if metrics["expected"] else 1.0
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
    """Join historical venue metadata by matchup, allowing one-minute midnight rollovers."""
    matches_by_index, ambiguous_indices = _match_schedule_to_espn(
        schedule_rows, espn_rows
    )
    enriched = []
    matched = 0
    ambiguous = 0
    neutral_true = 0
    neutral_false = 0
    neutral_unknown = 0
    settled_games = 0
    reversed_orientation_games = 0
    midnight_rollover_matches = 0
    for source in schedule_rows or []:
        row = dict(source)
        is_settled = "final" in str(row.get("status", "")).lower()
        if is_settled:
            settled_games += 1
        other = matches_by_index.get(len(enriched))
        if other is not None:
            if is_settled:
                matched += 1
            schedule_date = _date_key(row.get("date"))
            espn_date = _date_key(other.get("date"))
            date_delta_days = (
                (datetime.strptime(espn_date, "%Y-%m-%d").date()
                 - datetime.strptime(schedule_date, "%Y-%m-%d").date()).days
                if schedule_date and espn_date else 0
            )
            row["venue_date_match_delta_days"] = date_delta_days
            if is_settled and date_delta_days != 0:
                midnight_rollover_matches += 1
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
        elif len(enriched) in ambiguous_indices:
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
        "midnight_rollover_matches": midnight_rollover_matches,
        "neutral_site_true": neutral_true,
        "neutral_site_false": neutral_false,
        "neutral_site_unknown": neutral_unknown,
        "venue_source": "ESPN historical scoreboard",
    }
    return enriched, summary

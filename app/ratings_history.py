"""Append-only, timestamped adjusted-rating snapshots for leakage-safe research."""
from pathlib import Path

import pandas as pd

from models.projection import _norm_team


IDENTITY_COLUMNS = {"season", "team", "observed_at_utc"}


def append_ratings_snapshot(
    path: Path, season: int, observed_at_utc: str, ratings: pd.DataFrame
) -> pd.DataFrame:
    """Persist one validated ratings export with its actual source observation time."""
    if ratings is None or ratings.empty:
        return pd.DataFrame()
    observed = pd.to_datetime(observed_at_utc, utc=True, errors="coerce")
    if pd.isna(observed):
        raise ValueError("A valid ratings source observation timestamp is required")
    if "team" not in ratings.columns:
        raise ValueError("Ratings snapshot requires a team column")

    snapshot = ratings.copy()
    snapshot["team"] = snapshot["team"].astype(str).str.strip()
    snapshot = snapshot[snapshot["team"].ne("") & snapshot["team"].ne("nan")].copy()
    snapshot["_team_key"] = snapshot["team"].map(_norm_team)
    if snapshot["_team_key"].eq("").any() or snapshot["_team_key"].duplicated().any():
        raise ValueError("Ratings snapshot contains blank or duplicate normalized team names")
    snapshot["season"] = int(season)
    snapshot["observed_at_utc"] = observed.isoformat()
    snapshot = snapshot.drop(columns=["_team_key"])

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = pd.read_csv(path)
        combined = pd.concat([previous, snapshot], ignore_index=True, sort=False)
    else:
        combined = snapshot
    if not IDENTITY_COLUMNS.issubset(combined.columns):
        raise ValueError("Ratings history is missing snapshot identity fields")

    combined["_team_key"] = combined["team"].map(_norm_team)
    combined["_observed"] = pd.to_datetime(
        combined["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    combined = combined.dropna(subset=["_observed"])
    combined = combined.drop_duplicates(
        subset=["season", "_team_key", "_observed"], keep="last"
    )
    combined = combined.sort_values(
        ["season", "_observed", "_team_key"], kind="stable"
    ).drop(columns=["_team_key", "_observed"])
    combined.to_csv(path, index=False)
    return combined


def select_ratings_snapshot_asof(
    history: pd.DataFrame, team: str, season: int, tip_time_utc: str
) -> dict | None:
    """Return the latest team ratings row strictly before tip, never a future snapshot."""
    if history is None or history.empty:
        return None
    tip = pd.to_datetime(tip_time_utc, utc=True, errors="coerce")
    if pd.isna(tip):
        raise ValueError("A valid game tip timestamp is required")
    if not IDENTITY_COLUMNS.issubset(history.columns):
        raise ValueError("Ratings history is missing snapshot identity fields")
    key = _norm_team(team)
    candidates = history.copy()
    candidates["_team_key"] = candidates["team"].map(_norm_team)
    candidates["_observed"] = pd.to_datetime(
        candidates["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    candidates = candidates[
        pd.to_numeric(candidates["season"], errors="coerce").eq(int(season))
        & candidates["_team_key"].eq(key)
        & candidates["_observed"].notna()
        & candidates["_observed"].lt(tip)
    ]
    if candidates.empty:
        return None
    row = candidates.sort_values("_observed", kind="stable").iloc[-1]
    return row.drop(labels=["_team_key", "_observed"]).to_dict()



def _game_tip_utc(date_value, tip_value):
    """Parse the NCAA schedule's Eastern-local date and listed tip into UTC."""
    from zoneinfo import ZoneInfo
    import re

    if pd.isna(date_value) or pd.isna(tip_value):
        return pd.NaT
    clock = re.sub(r"\\s+(ET|EST|EDT)$", "", str(tip_value).strip(), flags=re.I)
    local = pd.to_datetime(f"{str(date_value).strip()} {clock}", errors="coerce")
    if pd.isna(local):
        return pd.NaT
    try:
        return local.tz_localize(
            ZoneInfo("America/New_York"), ambiguous="NaT", nonexistent="NaT"
        ).tz_convert("UTC")
    except (TypeError, ValueError):
        return pd.NaT


def _season_for_game(date_value):
    """NCAA season label: July-December dates belong to the following year."""
    parsed = pd.to_datetime(str(date_value), errors="coerce")
    if pd.isna(parsed):
        return None
    return int(parsed.year + 1 if parsed.month >= 7 else parsed.year)


def evaluate_ratings_history_backtest(
    schedule_path: Path, history_path: Path
) -> tuple[pd.DataFrame, dict]:
    """Replay the V1 efficiency baseline using only each team's latest pre-tip snapshot."""
    from models.projection import _norm_team, project_game

    empty = pd.DataFrame()
    if not schedule_path.exists() or not history_path.exists():
        return empty, {"status": "NO_DATA", "games": 0, "missing_snapshots": 0}
    schedule = pd.read_csv(schedule_path)
    history = pd.read_csv(history_path)
    if schedule.empty or history.empty:
        return empty, {"status": "NO_DATA", "games": 0, "missing_snapshots": 0}
    required = {"date", "tip_time", "home_team", "away_team", "status", "home_score", "away_score"}
    if not required.issubset(schedule.columns):
        return empty, {"status": "INVALID_SCHEDULE_SCHEMA", "games": 0, "missing_snapshots": 0}

    rows = []
    settled = schedule[
        schedule["status"].astype(str).str.lower().str.contains("final", na=False)
    ].copy()
    settled["home_score"] = pd.to_numeric(settled["home_score"], errors="coerce")
    settled["away_score"] = pd.to_numeric(settled["away_score"], errors="coerce")
    settled = settled[
        settled["home_score"].gt(0) & settled["away_score"].gt(0)
    ]
    missing_snapshots = 0
    before_archive_start = 0
    invalid_tips = 0
    archive_start = pd.to_datetime(history["observed_at_utc"], format="mixed", utc=True, errors="coerce").min()
    for game in settled.to_dict("records"):
        tip = _game_tip_utc(game["date"], game["tip_time"])
        if pd.isna(tip):
            invalid_tips += 1
            continue
        # Historical results before the first archived ratings timestamp are not
        # "missing team data"; they predate collection and cannot be backfilled safely.
        if pd.notna(archive_start) and tip <= archive_start:
            before_archive_start += 1
            continue
        season = game.get("season")
        if pd.isna(season) if season is not None else True:
            season = _season_for_game(game["date"])
        if season is None:
            invalid_tips += 1
            continue
        home = select_ratings_snapshot_asof(history, game["home_team"], int(season), tip)
        away = select_ratings_snapshot_asof(history, game["away_team"], int(season), tip)
        if home is None or away is None:
            missing_snapshots += 1
            continue
        lookup = {
            _norm_team(home["team"]): home,
            _norm_team(away["team"]): away,
        }
        neutral_raw = game.get("neutral_site", False)
        neutral = str(neutral_raw).strip().lower() in {"true", "1", "yes", "y"}
        projection = project_game(
            game["home_team"], game["away_team"], lookup, neutral_site=neutral
        )
        if projection is None:
            missing_snapshots += 1
            continue
        actual_margin = float(game["home_score"]) - float(game["away_score"])
        actual_total = float(game["home_score"]) + float(game["away_score"])
        rows.append({
            "game_id": game.get("game_id"),
            "date": game["date"],
            "tip_time": game["tip_time"],
            "home_team": game["home_team"],
            "away_team": game["away_team"],
            "actual_margin_home": actual_margin,
            "projected_margin_home": projection["projected_margin_home"],
            "margin_abs_error": abs(projection["projected_margin_home"] - actual_margin),
            "actual_total": actual_total,
            "projected_total": projection["projected_total"],
            "total_abs_error": abs(projection["projected_total"] - actual_total),
            "home_snapshot_at_utc": home["observed_at_utc"],
            "away_snapshot_at_utc": away["observed_at_utc"],
            "tip_time_utc": tip.isoformat(),
            "neutral_site": neutral,
        })
    results = pd.DataFrame(rows)
    games = len(results)
    summary = {
        "status": "INSUFFICIENT_SAMPLE" if games < 100 else "EVALUATION_ONLY",
        "games": games,
        "settled_games_available": int(len(settled)),
        "missing_snapshots": int(missing_snapshots),
        "games_before_archive_start": int(before_archive_start),
        "archive_start_utc": archive_start.isoformat() if pd.notna(archive_start) else None,
        "invalid_tip_rows": int(invalid_tips),
        "margin_mae": round(float(results["margin_abs_error"].mean()), 3) if games else None,
        "total_mae": round(float(results["total_abs_error"].mean()), 3) if games else None,
        "strict_pre_tip_only": True,
        "parameter_fitting": False,
    }
    if games == 0 and len(settled):
        summary["status"] = (
            "ARCHIVE_NOT_YET_COVERING_SETTLED_GAMES"
            if before_archive_start == len(settled) and missing_snapshots == 0
            else "WAITING_FOR_PRE_TIP_SNAPSHOTS"
        )
    return results if games else empty, summary

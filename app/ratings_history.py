"""Append-only, timestamped adjusted-rating snapshots for leakage-safe research."""
from pathlib import Path

import pandas as pd

from models.projection import _norm_team


def _date_block_bootstrap_mean_ci(
    values, dates, confidence=0.95, iterations=5000, seed=20261225
) -> dict:
    """Paired bootstrap by target date, preserving all same-date game clusters."""
    import numpy as np

    frame = pd.DataFrame({
        "value": pd.to_numeric(pd.Series(values), errors="coerce"),
        "date": pd.Series(dates).astype("string"),
    })
    frame["value"] = frame["value"].replace([np.inf, -np.inf], np.nan)
    frame = frame.dropna()
    frame = frame[frame["date"].str.strip().ne("")]
    if frame.empty:
        return {"games": 0, "dates": 0, "mean": None, "ci_low": None, "ci_high": None}
    groups = [
        group["value"].to_numpy(dtype=float)
        for _, group in frame.groupby("date", sort=True)
    ]
    n_dates = len(groups)
    mean = float(frame["value"].mean())
    if n_dates < 2:
        return {
            "games": int(len(frame)), "dates": n_dates, "mean": round(mean, 6),
            "ci_low": None, "ci_high": None,
        }
    rng = np.random.default_rng(seed)
    estimates = np.empty(max(100, int(iterations)), dtype=float)
    for index in range(len(estimates)):
        sampled = rng.integers(0, n_dates, size=n_dates)
        estimates[index] = np.concatenate([groups[item] for item in sampled]).mean()
    alpha = (1.0 - confidence) / 2.0
    low, high = np.quantile(estimates, [alpha, 1.0 - alpha])
    return {
        "games": int(len(frame)), "dates": n_dates, "mean": round(mean, 6),
        "ci_low": round(float(low), 6), "ci_high": round(float(high), 6),
    }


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
    clock = re.sub(r"\s+(ET|EST|EDT)$", "", str(tip_value).strip(), flags=re.I)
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
    schedule_path: Path, history_path: Path, factor_history_path: Path | None = None
) -> tuple[pd.DataFrame, dict]:
    """Replay V1 and V2 using each team's latest same-season snapshots strictly before tip."""
    from models.projection import (
        _norm_team, project_game, project_game_v2,
    )
    from app.feature_history import select_team_factor_snapshot_asof

    empty = pd.DataFrame()
    if not schedule_path.exists() or not history_path.exists():
        return empty, {"status": "NO_DATA", "games": 0, "missing_snapshots": 0}
    schedule = pd.read_csv(schedule_path)
    history = pd.read_csv(history_path)
    factor_history = (
        pd.read_csv(factor_history_path)
        if factor_history_path is not None and factor_history_path.exists()
        else pd.DataFrame()
    )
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

        home_factor = select_team_factor_snapshot_asof(
            factor_history, game["home_team"], int(season), tip
        ) if not factor_history.empty else None
        away_factor = select_team_factor_snapshot_asof(
            factor_history, game["away_team"], int(season), tip
        ) if not factor_history.empty else None
        factor_lookup = None
        if home_factor is not None and away_factor is not None:
            factor_lookup = {
                _norm_team(home_factor["team"]): home_factor,
                _norm_team(away_factor["team"]): away_factor,
            }
        v2_projection = project_game_v2(
            game["home_team"], game["away_team"], lookup,
            neutral_site=neutral, factor_lookup=factor_lookup,
        )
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
            "v2_projected_margin_home": v2_projection["v2_projected_margin_home"],
            "v2_margin_abs_error": abs(v2_projection["v2_projected_margin_home"] - actual_margin),
            "v2_projected_total": v2_projection["v2_projected_total"],
            "v2_total_abs_error": abs(v2_projection["v2_projected_total"] - actual_total),
            "v2_model": v2_projection["v2_model"],
            "v2_four_factor_status": v2_projection["v2_four_factor_status"],
            "home_factor_snapshot_at_utc": home_factor["observed_at_utc"] if home_factor else None,
            "away_factor_snapshot_at_utc": away_factor["observed_at_utc"] if away_factor else None,
            "home_snapshot_at_utc": home["observed_at_utc"],
            "away_snapshot_at_utc": away["observed_at_utc"],
            "tip_time_utc": tip.isoformat(),
            "neutral_site": neutral,
        })
    results = pd.DataFrame(rows)
    games = len(results)
    factor_applied = (
        results["v2_four_factor_status"].eq("APPLIED")
        if games else pd.Series(dtype=bool)
    )
    factor_games = int(factor_applied.sum()) if games else 0

    def _mae_delta(v2_column: str, v1_column: str, mask=None):
        if not games:
            return None
        subset = results.loc[mask] if mask is not None else results
        if subset.empty:
            return None
        return round(float(subset[v2_column].mean() - subset[v1_column].mean()), 3)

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
        "v2_games": int(results["v2_margin_abs_error"].notna().sum()) if games else 0,
        "v2_margin_mae": round(float(results["v2_margin_abs_error"].mean()), 3) if games else None,
        "v2_total_mae": round(float(results["v2_total_abs_error"].mean()), 3) if games else None,
        "v2_margin_mae_delta_vs_v1": _mae_delta("v2_margin_abs_error", "margin_abs_error"),
        "v2_total_mae_delta_vs_v1": _mae_delta("v2_total_abs_error", "total_abs_error"),
        "v2_margin_better_games": int((results["v2_margin_abs_error"] < results["margin_abs_error"]).sum()) if games else 0,
        "v2_total_better_games": int((results["v2_total_abs_error"] < results["total_abs_error"]).sum()) if games else 0,
        "v2_four_factor_games": factor_games,
        "v2_four_factor_v1_margin_mae": (
            round(float(results.loc[factor_applied, "margin_abs_error"].mean()), 3)
            if factor_games else None
        ),
        "v2_four_factor_v1_total_mae": (
            round(float(results.loc[factor_applied, "total_abs_error"].mean()), 3)
            if factor_games else None
        ),
        "v2_four_factor_margin_mae": (
            round(float(results.loc[factor_applied, "v2_margin_abs_error"].mean()), 3)
            if factor_games else None
        ),
        "v2_four_factor_total_mae": (
            round(float(results.loc[factor_applied, "v2_total_abs_error"].mean()), 3)
            if factor_games else None
        ),
        "v2_four_factor_margin_mae_delta_vs_v1": _mae_delta(
            "v2_margin_abs_error", "margin_abs_error", factor_applied
        ),
        "v2_four_factor_total_mae_delta_vs_v1": _mae_delta(
            "v2_total_abs_error", "total_abs_error", factor_applied
        ),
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


def _apply_walk_forward_hca_residual_adjustment(
    results: pd.DataFrame,
    minimum_home_games: int = 50,
    minimum_neutral_games: int = 20,
    home_prior_games: float = 100.0,
    neutral_prior_games: float = 40.0,
    max_adjustment_points: float = 5.0,
) -> pd.DataFrame:
    """Apply a shrunk HCA residual correction using strictly earlier game dates.

    The correction is the median V1 residual (actual minus projected margin)
    for prior non-neutral games minus the corresponding prior neutral-game
    median. It is estimated only from dates strictly before the target date,
    shrunk toward zero, capped, and applied only to non-neutral games. This is
    an evaluation-only calibration variant; it does not alter V1/V2 production
    projections.
    """
    if results is None or results.empty:
        return results.copy() if isinstance(results, pd.DataFrame) else pd.DataFrame()
    frame = results.copy()
    frame["_hca_date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["hca_residual_gap_estimate"] = pd.NA
    frame["hca_adjustment_weight"] = 0.0
    frame["hca_training_home_games"] = 0
    frame["hca_training_neutral_games"] = 0
    frame["hca_adjustment_points"] = 0.0
    frame["hca_adjusted_projected_margin_home"] = pd.to_numeric(
        frame["projected_margin_home"], errors="coerce"
    )
    for game_date in sorted(frame["_hca_date"].dropna().unique()):
        prior = frame[frame["_hca_date"] < game_date]
        prior_home = prior[~prior["neutral_site"].astype(bool)]
        prior_neutral = prior[prior["neutral_site"].astype(bool)]
        home_residuals = (
            pd.to_numeric(prior_home["actual_margin_home"], errors="coerce")
            - pd.to_numeric(prior_home["projected_margin_home"], errors="coerce")
        ).dropna()
        neutral_residuals = (
            pd.to_numeric(prior_neutral["actual_margin_home"], errors="coerce")
            - pd.to_numeric(prior_neutral["projected_margin_home"], errors="coerce")
        ).dropna()
        n_home, n_neutral = len(home_residuals), len(neutral_residuals)
        gap = None
        weight = 0.0
        adjustment = 0.0
        if n_home >= minimum_home_games and n_neutral >= minimum_neutral_games:
            gap = float(home_residuals.median() - neutral_residuals.median())
            weight = (
                n_home / (n_home + home_prior_games)
            ) * (
                n_neutral / (n_neutral + neutral_prior_games)
            )
            adjustment = max(
                -max_adjustment_points,
                min(max_adjustment_points, gap * weight),
            )
        current_day = frame["_hca_date"].eq(game_date)
        frame.loc[current_day, "hca_residual_gap_estimate"] = gap
        frame.loc[current_day, "hca_adjustment_weight"] = weight
        frame.loc[current_day, "hca_training_home_games"] = n_home
        frame.loc[current_day, "hca_training_neutral_games"] = n_neutral
        apply_to_home = current_day & ~frame["neutral_site"].astype(bool)
        frame.loc[apply_to_home, "hca_adjustment_points"] = adjustment
        frame.loc[apply_to_home, "hca_adjusted_projected_margin_home"] = (
            pd.to_numeric(frame.loc[apply_to_home, "projected_margin_home"], errors="coerce")
            + adjustment
        )
    frame["hca_adjusted_margin_abs_error"] = (
        frame["hca_adjusted_projected_margin_home"]
        - pd.to_numeric(frame["actual_margin_home"], errors="coerce")
    ).abs()
    return frame.drop(columns=["_hca_date"])



def _apply_walk_forward_linear_margin_calibration(
    results: pd.DataFrame,
    prediction_column: str,
    prefix: str,
    minimum_prior_games: int = 100,
    shrinkage: float = 0.5,
    max_adjustment_points: float = 5.0,
) -> pd.DataFrame:
    """Evaluate a conservative linear margin calibration using strictly earlier dates.

    For each target date, fit actual margin on the selected model's predicted
    margin using only games from earlier Eastern dates. The fitted map is blended
    50% toward identity by default. This is an evaluation-only overlay; it never
    mutates the production V1/V2 projection columns.
    """
    if results is None or results.empty:
        return results.copy() if isinstance(results, pd.DataFrame) else pd.DataFrame()
    if prediction_column not in results.columns:
        raise ValueError(f"Missing margin prediction column: {prediction_column}")
    if not 0.0 <= shrinkage <= 1.0:
        raise ValueError("Margin calibration shrinkage must be between 0 and 1")
    if max_adjustment_points <= 0:
        raise ValueError("Maximum margin calibration adjustment must be positive")

    frame = results.copy()
    date_column = f"_{prefix}_date"
    frame[date_column] = pd.to_datetime(frame["date"], errors="coerce")
    calibrated_column = f"{prefix}_calibrated_projected_margin_home"
    frame[f"{prefix}_calibration_training_games"] = 0
    frame[f"{prefix}_calibration_slope"] = 1.0
    frame[f"{prefix}_calibration_intercept"] = 0.0
    frame[f"{prefix}_calibration_adjustment_points"] = 0.0
    frame[calibrated_column] = pd.to_numeric(frame[prediction_column], errors="coerce")

    for game_date in sorted(frame[date_column].dropna().unique()):
        prior = frame[frame[date_column] < game_date]
        prior_x = pd.to_numeric(prior[prediction_column], errors="coerce")
        prior_y = pd.to_numeric(prior["actual_margin_home"], errors="coerce")
        valid_prior = pd.DataFrame({"x": prior_x, "y": prior_y}).dropna()
        training_games = len(valid_prior)
        slope, intercept = 1.0, 0.0
        if training_games >= minimum_prior_games:
            x_mean = float(valid_prior["x"].mean())
            y_mean = float(valid_prior["y"].mean())
            centered_x = valid_prior["x"] - x_mean
            variance = float((centered_x ** 2).sum())
            if variance > 0:
                covariance = float((centered_x * (valid_prior["y"] - y_mean)).sum())
                slope = covariance / variance
                intercept = y_mean - slope * x_mean

        current_day = frame[date_column].eq(game_date)
        current_prediction = pd.to_numeric(frame.loc[current_day, prediction_column], errors="coerce")
        fitted_prediction = intercept + slope * current_prediction
        adjustment = (
            shrinkage * (fitted_prediction - current_prediction)
        ).clip(lower=-max_adjustment_points, upper=max_adjustment_points)
        frame.loc[current_day, f"{prefix}_calibration_training_games"] = training_games
        frame.loc[current_day, f"{prefix}_calibration_slope"] = slope
        frame.loc[current_day, f"{prefix}_calibration_intercept"] = intercept
        frame.loc[current_day, f"{prefix}_calibration_adjustment_points"] = adjustment.fillna(0.0)
        frame.loc[current_day, calibrated_column] = current_prediction + adjustment

    frame[f"{prefix}_calibrated_margin_abs_error"] = (
        frame[calibrated_column] - pd.to_numeric(frame["actual_margin_home"], errors="coerce")
    ).abs()
    return frame.drop(columns=[date_column])

def evaluate_torvik_daily_archive_backtest(
    schedule_path: Path, archive_path: Path
) -> tuple[pd.DataFrame, dict]:
    """Replay V1 and interaction-only V2 from the prior day's post-game ratings snapshot.

    The source archive is date-keyed rather than timestamp-keyed. Its published
    contract describes each row as ratings after that date's games. We therefore
    use only the prior Eastern calendar day's snapshot for a game and never
    manufacture a capture timestamp. Four-Factor adjustments are unavailable in
    this archive and are not included in this comparison.
    """
    from datetime import timedelta
    from models.projection import project_game, project_game_v2, HOME_COURT_POINTS

    empty = pd.DataFrame()
    if not schedule_path.exists() or not archive_path.exists():
        return empty, {"status": "NO_DATA", "games": 0, "missing_snapshots": 0}
    schedule = pd.read_csv(schedule_path)
    archive = pd.read_csv(archive_path)
    required_schedule = {
        "date", "home_team", "away_team", "status", "home_score", "away_score"
    }
    required_archive = {"season", "date", "team", "adj_oe", "adj_de", "adj_tempo"}
    if not required_schedule.issubset(schedule.columns):
        return empty, {"status": "INVALID_SCHEDULE_SCHEMA", "games": 0, "missing_snapshots": 0}
    if not required_archive.issubset(archive.columns):
        return empty, {"status": "INVALID_ARCHIVE_SCHEMA", "games": 0, "missing_snapshots": 0}
    if schedule.empty or archive.empty:
        return empty, {"status": "NO_DATA", "games": 0, "missing_snapshots": 0}

    archive = archive.copy()
    archive["season"] = pd.to_numeric(archive["season"], errors="coerce")
    archive["_date"] = pd.to_datetime(archive["date"], errors="coerce").dt.date
    archive["_team_key"] = archive["team"].map(_norm_team)
    archive = archive.dropna(subset=["season", "_date", "adj_oe", "adj_de", "adj_tempo"])
    archive = archive.drop_duplicates(["season", "_date", "team"], keep="last")
    if archive.duplicated(["season", "_date", "_team_key"]).any():
        raise ValueError("Torvik archive contains normalized team-name collisions on a snapshot date")
    archive_start = archive["_date"].min()
    settled = schedule[
        schedule["status"].astype(str).str.lower().str.contains("final", na=False)
    ].copy()
    settled["home_score"] = pd.to_numeric(settled["home_score"], errors="coerce")
    settled["away_score"] = pd.to_numeric(settled["away_score"], errors="coerce")
    settled = settled[settled["home_score"].gt(0) & settled["away_score"].gt(0)]

    rows = []
    missing_snapshots = 0
    missing_prior_day_snapshot = 0
    missing_home_team = 0
    missing_away_team = 0
    missing_both_teams = 0
    unknown_neutral_site = 0
    before_archive_start = 0
    invalid_tips = 0
    for game in settled.to_dict("records"):
        game_date = pd.to_datetime(game.get("date"), errors="coerce")
        if pd.isna(game_date):
            invalid_tips += 1
            continue
        # Scoreboard timestamps may be UTC instants; the schedule's game date
        # and the archive's date key are Eastern-local calendar dates.
        if getattr(game_date, "tzinfo", None) is not None:
            game_date = game_date.tz_convert("America/New_York")
        game_date = game_date.date()
        snapshot_date = game_date - timedelta(days=1)
        season_value = game.get("season")
        season = (
            int(season_value) if season_value is not None and pd.notna(season_value)
            else _season_for_game(game.get("date"))
        )
        if season is None:
            invalid_tips += 1
            continue
        if pd.notna(archive_start) and snapshot_date < archive_start:
            before_archive_start += 1
            continue
        snapshot = archive[
            archive["season"].eq(int(season)) & archive["_date"].eq(snapshot_date)
        ]
        if snapshot.empty:
            missing_snapshots += 1
            missing_prior_day_snapshot += 1
            continue
        lookup = {}
        for row in snapshot.to_dict("records"):
            key = row["_team_key"]
            if not key:
                continue
            if key in lookup:
                raise ValueError("Torvik archive contains duplicate normalized team names for one date")
            lookup[key] = {
                **row,
                "adjoe": row["adj_oe"],
                "adjde": row["adj_de"],
                "adjt": row["adj_tempo"],
                "rank": row.get("rk", row.get("rank")),
            }
        home_key = _norm_team(game["home_team"])
        away_key = _norm_team(game["away_team"])
        has_home = home_key in lookup
        has_away = away_key in lookup
        if not has_home:
            missing_home_team += 1
        if not has_away:
            missing_away_team += 1
        if not has_home and not has_away:
            missing_both_teams += 1
        if not has_home or not has_away:
            missing_snapshots += 1
            continue
        neutral_raw = game.get("neutral_site")
        neutral_text = str(neutral_raw).strip().lower()
        if neutral_text in {"true", "1", "yes", "y"}:
            neutral = True
        elif neutral_text in {"false", "0", "no", "n"}:
            neutral = False
        else:
            # Unknown is not synonymous with a true home game. Exclude it from
            # venue-sensitive projections until an independent source resolves it.
            unknown_neutral_site += 1
            continue
        v1 = project_game(game["home_team"], game["away_team"], lookup, neutral_site=neutral)
        v2 = project_game_v2(game["home_team"], game["away_team"], lookup, neutral_site=neutral)
        if v1 is None or v2 is None:
            missing_snapshots += 1
            continue
        actual_margin = float(game["home_score"]) - float(game["away_score"])
        actual_total = float(game["home_score"]) + float(game["away_score"])
        rows.append({
            "game_id": game.get("game_id"),
            "date": game.get("date"),
            "season": int(season),
            "snapshot_date": snapshot_date.isoformat(),
            "home_team": game["home_team"],
            "away_team": game["away_team"],
            "neutral_site": neutral,
            "venue": game.get("venue"),
            "venue_city": game.get("venue_city"),
            "venue_state": game.get("venue_state"),
            "venue_metadata_source": game.get("venue_metadata_source"),
            "team_orientation_source": game.get("team_orientation_source"),
            "actual_margin_home": actual_margin,
            "projected_margin_home": v1["projected_margin_home"],
            "projected_pace": v1["projected_pace"],
            "margin_abs_error": abs(v1["projected_margin_home"] - actual_margin),
            "actual_total": actual_total,
            "projected_total": v1["projected_total"],
            "total_abs_error": abs(v1["projected_total"] - actual_total),
            "v1_hca_neutral_projected_total": (
                v1["projected_total"] - (0.0 if neutral else HOME_COURT_POINTS)
            ),
            "v1_hca_neutral_total_abs_error": abs(
                v1["projected_total"] - (0.0 if neutral else HOME_COURT_POINTS) - actual_total
            ),
            "v2_projected_margin_home": v2["v2_projected_margin_home"],
            "v2_margin_abs_error": abs(v2["v2_projected_margin_home"] - actual_margin),
            "v2_projected_total": v2["v2_projected_total"],
            "v2_total_abs_error": abs(v2["v2_projected_total"] - actual_total),
            "v2_model": "v2_interaction_fallback_v1",
            "v2_four_factor_status": "NOT_IN_DAILY_ARCHIVE",
            "ratings_source": "billmill basketball-data Torvik daily archive",
        })
    results = pd.DataFrame(rows)
    if not results.empty:
        results = _apply_walk_forward_hca_residual_adjustment(results)
        results = _apply_walk_forward_linear_margin_calibration(
            results, "projected_margin_home", "v1_margin_calibration"
        )
        results = _apply_walk_forward_linear_margin_calibration(
            results, "v2_projected_margin_home", "v2_margin_calibration"
        )
        from models.walk_forward import apply_walk_forward_ridge_calibration
        results = apply_walk_forward_ridge_calibration(results)
        # Refit the same walk-forward calibrator using V2's own projections.
        # This is a distinct challenger candidate, not V1-trained calibration
        # applied to V2. It uses the identical date/season eligibility policy.
        v2_ridge = apply_walk_forward_ridge_calibration(
            results,
            margin_column="v2_projected_margin_home",
            total_column="v2_projected_total",
        )
        results["v2_ridge_training_games"] = v2_ridge["v4_ridge_training_games"]
        results["v2_ridge_status"] = v2_ridge["v4_ridge_status"]
        results["v2_ridge_margin"] = v2_ridge["v4_ridge_margin"]
        results["v2_ridge_total"] = v2_ridge["v4_ridge_total"]
        results["v2_ridge_margin_abs_error"] = v2_ridge["v4_ridge_margin_abs_error"]
        results["v2_ridge_total_abs_error"] = v2_ridge["v4_ridge_total_abs_error"]
    games = len(results)
    if games:
        margin_delta = results["v2_margin_abs_error"] - results["margin_abs_error"]
        total_delta = results["v2_total_abs_error"] - results["total_abs_error"]
        hca_neutral_total_delta = (
            results["v2_total_abs_error"] - results["v1_hca_neutral_total_abs_error"]
        )
        hca_adjusted_margin_delta = (
            results["hca_adjusted_margin_abs_error"] - results["margin_abs_error"]
        )
        hca_ci = _date_block_bootstrap_mean_ci(hca_adjusted_margin_delta, results["date"], seed=20261214)
        margin_ci = _date_block_bootstrap_mean_ci(margin_delta, results["date"], seed=20261211)
        total_ci = _date_block_bootstrap_mean_ci(total_delta, results["date"], seed=20261212)
        hca_neutral_total_ci = _date_block_bootstrap_mean_ci(
            hca_neutral_total_delta, results["date"], seed=20261213
        )
        v1_margin_calibration_delta = (
            results["v1_margin_calibration_calibrated_margin_abs_error"]
            - results["margin_abs_error"]
        )
        v2_margin_calibration_delta = (
            results["v2_margin_calibration_calibrated_margin_abs_error"]
            - results["v2_margin_abs_error"]
        )
        v1_margin_calibration_ci = _date_block_bootstrap_mean_ci(
            v1_margin_calibration_delta, results["date"], seed=20261215
        )
        v2_margin_calibration_ci = _date_block_bootstrap_mean_ci(
            v2_margin_calibration_delta, results["date"], seed=20261216
        )
        v1_margin_error = results["projected_margin_home"] - results["actual_margin_home"]
        v2_margin_error = results["v2_projected_margin_home"] - results["actual_margin_home"]
        hca_adjusted_margin_error = (
            results["hca_adjusted_projected_margin_home"] - results["actual_margin_home"]
        )
        v1_margin_calibrated_error = (
            results["v1_margin_calibration_calibrated_projected_margin_home"]
            - results["actual_margin_home"]
        )
        v2_margin_calibrated_error = (
            results["v2_margin_calibration_calibrated_projected_margin_home"]
            - results["actual_margin_home"]
        )
        hca_adjusted_winner = results["hca_adjusted_projected_margin_home"].apply(
            lambda value: 1 if value > 0 else -1 if value < 0 else 0
        )
        v1_margin_calibrated_winner = results["v1_margin_calibration_calibrated_projected_margin_home"].apply(
            lambda value: 1 if value > 0 else -1 if value < 0 else 0
        )
        v2_margin_calibrated_winner = results["v2_margin_calibration_calibrated_projected_margin_home"].apply(
            lambda value: 1 if value > 0 else -1 if value < 0 else 0
        )
        v1_total_error = results["projected_total"] - results["actual_total"]
        v2_total_error = results["v2_projected_total"] - results["actual_total"]
        v4_rows = results[results["v4_ridge_status"].eq("APPLIED")].copy()
        v4_margin_delta = v4_rows["v4_ridge_margin_abs_error"] - v4_rows["margin_abs_error"]
        v4_total_delta = v4_rows["v4_ridge_total_abs_error"] - v4_rows["total_abs_error"]
        v4_margin_ci = _date_block_bootstrap_mean_ci(v4_margin_delta, v4_rows["date"], seed=20261217)
        v4_total_ci = _date_block_bootstrap_mean_ci(v4_total_delta, v4_rows["date"], seed=20261218)
        v4_margin_delta_vs_linear = (
            v4_rows["v4_ridge_margin_abs_error"]
            - v4_rows["v1_margin_calibration_calibrated_margin_abs_error"]
        )
        v4_total_delta_vs_hca_neutral = (
            v4_rows["v4_ridge_total_abs_error"] - v4_rows["v1_hca_neutral_total_abs_error"]
        )
        v4_margin_linear_ci = _date_block_bootstrap_mean_ci(v4_margin_delta_vs_linear, v4_rows["date"], seed=20261219)
        v4_total_hca_ci = _date_block_bootstrap_mean_ci(v4_total_delta_vs_hca_neutral, v4_rows["date"], seed=20261220)
        v4_winner = v4_rows["v4_ridge_margin"].apply(
            lambda value: 1 if value > 0 else -1 if value < 0 else 0
        )
        v4_actual_winner = v4_rows["actual_margin_home"].apply(
            lambda value: 1 if value > 0 else -1 if value < 0 else 0
        )
        v2_ridge_rows = results[results["v2_ridge_status"].eq("APPLIED")].copy()
        v2_ridge_margin_delta = (
            v2_ridge_rows["v2_ridge_margin_abs_error"]
            - v2_ridge_rows["v2_margin_abs_error"]
        )
        v2_ridge_total_delta = (
            v2_ridge_rows["v2_ridge_total_abs_error"]
            - v2_ridge_rows["v2_total_abs_error"]
        )
        v2_ridge_margin_ci = _date_block_bootstrap_mean_ci(
            v2_ridge_margin_delta, v2_ridge_rows["date"], seed=20261221
        )
        v2_ridge_total_ci = _date_block_bootstrap_mean_ci(
            v2_ridge_total_delta, v2_ridge_rows["date"], seed=20261222
        )
        actual_winner = results["actual_margin_home"].apply(lambda value: 1 if value > 0 else -1 if value < 0 else 0)
        v1_winner = results["projected_margin_home"].apply(lambda value: 1 if value > 0 else -1 if value < 0 else 0)
        v2_winner = results["v2_projected_margin_home"].apply(lambda value: 1 if value > 0 else -1 if value < 0 else 0)
    else:
        margin_delta = total_delta = hca_neutral_total_delta = hca_adjusted_margin_delta = pd.Series(dtype=float)
        v1_margin_calibration_delta = v2_margin_calibration_delta = pd.Series(dtype=float)
        margin_ci = total_ci = hca_neutral_total_ci = hca_ci = {"ci_low": None, "ci_high": None}
        v1_margin_calibration_ci = v2_margin_calibration_ci = {"ci_low": None, "ci_high": None}
        v1_margin_error = v2_margin_error = v1_total_error = v2_total_error = pd.Series(dtype=float)
        v1_margin_calibrated_error = v2_margin_calibrated_error = pd.Series(dtype=float)
        actual_winner = v1_winner = v2_winner = pd.Series(dtype=float)
        hca_adjusted_winner = v1_margin_calibrated_winner = v2_margin_calibrated_winner = pd.Series(dtype=float)
        v4_rows = pd.DataFrame()
        v4_margin_delta = v4_total_delta = v4_margin_delta_vs_linear = v4_total_delta_vs_hca_neutral = pd.Series(dtype=float)
        v4_margin_ci = v4_total_ci = v4_margin_linear_ci = v4_total_hca_ci = {"ci_low": None, "ci_high": None}
        v4_winner = v4_actual_winner = pd.Series(dtype=float)
        v2_ridge_rows = pd.DataFrame()
        v2_ridge_margin_delta = v2_ridge_total_delta = pd.Series(dtype=float)
        v2_ridge_margin_ci = v2_ridge_total_ci = {"ci_low": None, "ci_high": None}

    summary = {
        "status": "INSUFFICIENT_SAMPLE" if games < 100 else "EVALUATION_ONLY",
        "games": games,
        "settled_games_available": int(len(settled)),
        "missing_snapshots": int(missing_snapshots),
        "missing_prior_day_snapshot": int(missing_prior_day_snapshot),
        "missing_home_team_rating": int(missing_home_team),
        "missing_away_team_rating": int(missing_away_team),
        "missing_both_team_ratings": int(missing_both_teams),
        "unknown_neutral_site_excluded": int(unknown_neutral_site),
        "games_before_archive_start": int(before_archive_start),
        "archive_start_date": archive_start.isoformat() if pd.notna(archive_start) else None,
        "invalid_date_rows": int(invalid_tips),
        "v1_margin_mae": round(float(results["margin_abs_error"].mean()), 3) if games else None,
        "v1_margin_rmse": round(float((v1_margin_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "v1_margin_bias": round(float(v1_margin_error.mean()), 3) if games else None,
        "v1_winner_accuracy_pct": round(float((v1_winner == actual_winner).mean() * 100), 1) if games else None,
        "v1_total_mae": round(float(results["total_abs_error"].mean()), 3) if games else None,
        "v1_hca_neutral_total_mae": round(float(results["v1_hca_neutral_total_abs_error"].mean()), 3) if games else None,
        "v1_hca_total_convention_mae_delta": round(
            float(results["total_abs_error"].mean() - results["v1_hca_neutral_total_abs_error"].mean()), 3
        ) if games else None,
        "v1_total_rmse": round(float((v1_total_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "v1_total_bias": round(float(v1_total_error.mean()), 3) if games else None,
        "v2_interaction_margin_mae": round(float(results["v2_margin_abs_error"].mean()), 3) if games else None,
        "v2_interaction_margin_rmse": round(float((v2_margin_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "v2_interaction_margin_bias": round(float(v2_margin_error.mean()), 3) if games else None,
        "v2_interaction_winner_accuracy_pct": round(float((v2_winner == actual_winner).mean() * 100), 1) if games else None,
        "v2_interaction_total_mae": round(float(results["v2_total_abs_error"].mean()), 3) if games else None,
        "v2_interaction_total_rmse": round(float((v2_total_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "v2_interaction_total_bias": round(float(v2_total_error.mean()), 3) if games else None,
        "v2_minus_v1_margin_mae": round(float(margin_delta.mean()), 3) if games else None,
        "v2_minus_v1_margin_mae_ci95_low": margin_ci["ci_low"],
        "v2_minus_v1_margin_mae_ci95_high": margin_ci["ci_high"],
        "v2_minus_v1_total_mae": round(float(total_delta.mean()), 3) if games else None,
        "v2_minus_v1_total_mae_ci95_low": total_ci["ci_low"],
        "v2_minus_v1_total_mae_ci95_high": total_ci["ci_high"],
        "v2_minus_v1_hca_neutral_total_mae": round(float(hca_neutral_total_delta.mean()), 3) if games else None,
        "v2_minus_v1_hca_neutral_total_mae_ci95_low": hca_neutral_total_ci["ci_low"],
        "v2_minus_v1_hca_neutral_total_mae_ci95_high": hca_neutral_total_ci["ci_high"],
        "walk_forward_hca_adjusted_margin_mae": round(float(results["hca_adjusted_margin_abs_error"].mean()), 3) if games else None,
        "walk_forward_hca_adjusted_margin_rmse": round(float((hca_adjusted_margin_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "walk_forward_hca_adjusted_margin_bias": round(float(hca_adjusted_margin_error.mean()), 3) if games else None,
        "walk_forward_hca_adjusted_winner_accuracy_pct": round(float((hca_adjusted_winner == actual_winner).mean() * 100), 1) if games else None,
        "walk_forward_hca_adjusted_margin_mae_delta_vs_v1": round(float(hca_adjusted_margin_delta.mean()), 3) if games else None,
        "walk_forward_hca_adjusted_margin_mae_delta_ci95_low": hca_ci["ci_low"],
        "walk_forward_hca_adjusted_margin_mae_delta_ci95_high": hca_ci["ci_high"],
        "walk_forward_v1_margin_calibration_mae": round(float(results["v1_margin_calibration_calibrated_margin_abs_error"].mean()), 3) if games else None,
        "walk_forward_v1_margin_calibration_winner_accuracy_pct": round(float((v1_margin_calibrated_winner == actual_winner).mean() * 100), 1) if games else None,
        "walk_forward_v1_margin_calibration_mae_delta_vs_v1": round(float(v1_margin_calibration_delta.mean()), 3) if games else None,
        "walk_forward_v1_margin_calibration_mae_delta_ci95_low": v1_margin_calibration_ci["ci_low"],
        "walk_forward_v1_margin_calibration_mae_delta_ci95_high": v1_margin_calibration_ci["ci_high"],
        "walk_forward_v2_margin_calibration_mae": round(float(results["v2_margin_calibration_calibrated_margin_abs_error"].mean()), 3) if games else None,
        "walk_forward_v2_margin_calibration_rmse": round(float((v2_margin_calibrated_error.pow(2).mean()) ** 0.5), 3) if games else None,
        "walk_forward_v2_margin_calibration_bias": round(float(v2_margin_calibrated_error.mean()), 3) if games else None,
        "walk_forward_v2_margin_calibration_winner_accuracy_pct": round(float((v2_margin_calibrated_winner == actual_winner).mean() * 100), 1) if games else None,
        "walk_forward_v2_margin_calibration_mae_delta_vs_v2": round(float(v2_margin_calibration_delta.mean()), 3) if games else None,
        "walk_forward_v2_margin_calibration_mae_delta_ci95_low": v2_margin_calibration_ci["ci_low"],
        "walk_forward_v2_margin_calibration_mae_delta_ci95_high": v2_margin_calibration_ci["ci_high"],
        "walk_forward_v2_margin_calibration_training_games_median": int(results["v2_margin_calibration_calibration_training_games"].median()) if games else 0,
        "walk_forward_v2_margin_calibration_mean_slope": round(float(results["v2_margin_calibration_calibration_slope"].mean()), 3) if games else None,
        "walk_forward_v2_margin_calibration_mean_intercept": round(float(results["v2_margin_calibration_calibration_intercept"].mean()), 3) if games else None,
        "walk_forward_v2_margin_calibration_mean_adjustment_points": round(float(results["v2_margin_calibration_calibration_adjustment_points"].mean()), 3) if games else None,
        "v4_ridge_applied_games": int(results["v4_ridge_status"].eq("APPLIED").sum()) if games else 0,
        "v4_ridge_minimum_prior_games": 150,
        "v4_ridge_alpha": 25.0,
        "v4_ridge_margin_mae": round(float(results.loc[results["v4_ridge_status"].eq("APPLIED"), "v4_ridge_margin_abs_error"].mean()), 3) if games and results["v4_ridge_status"].eq("APPLIED").any() else None,
        "v4_ridge_total_mae": round(float(results.loc[results["v4_ridge_status"].eq("APPLIED"), "v4_ridge_total_abs_error"].mean()), 3) if games and results["v4_ridge_status"].eq("APPLIED").any() else None,
        "v4_ridge_margin_mae_delta_vs_v1_same_games": round(float((results.loc[results["v4_ridge_status"].eq("APPLIED"), "v4_ridge_margin_abs_error"] - results.loc[results["v4_ridge_status"].eq("APPLIED"), "margin_abs_error"]).mean()), 3) if games and results["v4_ridge_status"].eq("APPLIED").any() else None,
        "v4_ridge_total_mae_delta_vs_v1_same_games": round(float(v4_total_delta.mean()), 3) if len(v4_rows) else None,
        "v4_ridge_margin_mae_delta_ci95_low": v4_margin_ci["ci_low"],
        "v4_ridge_margin_mae_delta_ci95_high": v4_margin_ci["ci_high"],
        "v4_ridge_total_mae_delta_ci95_low": v4_total_ci["ci_low"],
        "v4_ridge_total_mae_delta_ci95_high": v4_total_ci["ci_high"],
        "v4_ridge_margin_mae_delta_vs_linear_calibration": round(float(v4_margin_delta_vs_linear.mean()), 3) if len(v4_rows) else None,
        "v4_ridge_margin_mae_delta_vs_linear_calibration_ci95_low": v4_margin_linear_ci["ci_low"],
        "v4_ridge_margin_mae_delta_vs_linear_calibration_ci95_high": v4_margin_linear_ci["ci_high"],
        "v4_ridge_total_mae_delta_vs_hca_neutral_v1_ci95_low": v4_total_hca_ci["ci_low"],
        "v4_ridge_total_mae_delta_vs_hca_neutral_v1_ci95_high": v4_total_hca_ci["ci_high"],
        "v4_ridge_margin_winner_accuracy_pct": round(float((v4_winner == v4_actual_winner).mean() * 100), 1) if len(v4_rows) else None,
        "v4_ridge_status": "SHADOW_ONLY; expanding same-season training; prior dates only; 150-game minimum; ridge alpha 25; V1-input calibration candidate only; no production or wager use",
        "v2_ridge_applied_games": int(len(v2_ridge_rows)),
        "v2_ridge_evaluation_dates": int(v2_ridge_rows["date"].astype("string").nunique()) if len(v2_ridge_rows) else 0,
        "v2_ridge_minimum_prior_games": 150,
        "v2_ridge_alpha": 25.0,
        "v2_ridge_margin_mae": round(float(v2_ridge_rows["v2_ridge_margin_abs_error"].mean()), 3) if len(v2_ridge_rows) else None,
        "v2_ridge_total_mae": round(float(v2_ridge_rows["v2_ridge_total_abs_error"].mean()), 3) if len(v2_ridge_rows) else None,
        "v2_ridge_margin_mae_delta_vs_v2_same_games": round(float(v2_ridge_margin_delta.mean()), 3) if len(v2_ridge_rows) else None,
        "v2_ridge_margin_mae_delta_ci95_low": v2_ridge_margin_ci["ci_low"],
        "v2_ridge_margin_mae_delta_ci95_high": v2_ridge_margin_ci["ci_high"],
        "v2_ridge_total_mae_delta_vs_v2_same_games": round(float(v2_ridge_total_delta.mean()), 3) if len(v2_ridge_rows) else None,
        "v2_ridge_total_mae_delta_ci95_low": v2_ridge_total_ci["ci_low"],
        "v2_ridge_total_mae_delta_ci95_high": v2_ridge_total_ci["ci_high"],
        "v2_ridge_status": "SHADOW_ONLY; calibrator trained on V2 projections; expanding same-season prior dates only; 150-game minimum; alpha 25; independent margin/total evaluation",
        "walk_forward_margin_calibration_shrinkage": 0.5,
        "walk_forward_margin_calibration_minimum_prior_games": 100,
        "walk_forward_margin_calibration_max_adjustment_points": 5.0,
        "walk_forward_margin_calibration_method": "prior Eastern dates only; OLS actual margin on projected margin; 50% shrinkage toward identity; minimum 100 prior games; cap +/-5 points; evaluation only",
        "walk_forward_margin_calibration_parameter_fitting": True,
        "walk_forward_hca_adjusted_better_games": int((hca_adjusted_margin_delta < 0).sum()) if games else 0,
        "walk_forward_hca_adjustment_mean_non_neutral": round(float(results.loc[~results["neutral_site"], "hca_adjustment_points"].mean()), 3) if games and (~results["neutral_site"]).any() else 0.0,
        "walk_forward_hca_adjustment_median_non_neutral": round(float(results.loc[~results["neutral_site"], "hca_adjustment_points"].median()), 3) if games and (~results["neutral_site"]).any() else 0.0,
        "walk_forward_hca_adjustment_max_points": 5.0,
        "walk_forward_hca_method": "prior_date_median_home_residual_minus_neutral_residual; shrink n_home/(n_home+100)*n_neutral/(n_neutral+40); cap +/-5; apply non-neutral only",
        "paired_uncertainty_method": "paired_target_date_block_bootstrap_percentile_95pct",
        "evaluation_dates": int(results["date"].astype("string").nunique()) if games else 0,
        "v4_ridge_evaluation_dates": int(v4_rows["date"].astype("string").nunique()) if len(v4_rows) else 0,
        "v2_margin_better_games": int((margin_delta < 0).sum()) if games else 0,
        "v2_total_better_games": int((total_delta < 0).sum()) if games else 0,
        "neutral_site_status_required": True,
        "hca_treatment_policy": "Raw V1/V2 total comparison differs by HCA convention; apples-to-apples V2 comparison uses V1 total minus HCA for non-neutral games.",
        "snapshot_policy": "prior_eastern_calendar_day_post_game_snapshot_only",
        "four_factor_adjustments_included": False,
        "parameter_fitting": False,
    }
    if games == 0 and len(settled):
        if before_archive_start == len(settled) and missing_snapshots == 0:
            summary["status"] = "ARCHIVE_NOT_YET_COVERING_SETTLED_GAMES"
        elif unknown_neutral_site and missing_snapshots == 0:
            summary["status"] = "WAITING_FOR_VENUE_METADATA"
        else:
            summary["status"] = "WAITING_FOR_PRIOR_DAY_SNAPSHOTS"
    return results if games else empty, summary

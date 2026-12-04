"""Leakage-aware exploratory evaluation of player-minute baselines.

This is a descriptive research diagnostic, not an expected-minutes production model.
The historical provider file is filtered strictly by Eastern game date, excluding
all same-day and future games. It is not a timestamped historical source archive.
"""
import math
import pandas as pd


def evaluate_player_minutes_walk_forward(
    player_games: pd.DataFrame,
    minimum_prior_games: int = 3,
    minimum_review_rows: int = 1000,
):
    detail_columns = [
        "game_id", "game_date", "athlete_id", "team_id", "player_name",
        "prior_games", "last5_games", "actual_minutes",
        "season_average_minutes", "last5_average_minutes",
        "cutoff_basis",
    ]
    summary_columns = [
        "baseline", "observations", "unique_players", "unique_target_games",
        "mae_minutes", "median_absolute_error_minutes", "rmse_minutes",
        "bias_minutes", "mean_actual_minutes", "mean_predicted_minutes",
        "status", "parameter_fitting", "cutoff_basis",
    ]
    empty_detail = pd.DataFrame(columns=detail_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    required = {"game_id", "game_date", "athlete_id", "team_id", "minutes"}
    if player_games is None or player_games.empty or not required.issubset(player_games.columns):
        return empty_detail, empty_summary
    frame = player_games.copy()
    frame["game_date"] = pd.to_datetime(frame["game_date"], utc=True, errors="coerce")
    frame["minutes"] = pd.to_numeric(frame["minutes"], errors="coerce")
    for column in ("game_id", "athlete_id", "team_id"):
        frame[column] = frame[column].astype("string").str.strip()
    frame = frame.dropna(subset=[
        "game_date", "minutes", "game_id", "athlete_id", "team_id"
    ]).copy()
    frame = frame[
        frame["game_id"].ne("") & frame["athlete_id"].ne("")
        & frame["team_id"].ne("") & frame["minutes"].between(0, 65)
    ].copy()
    if frame.empty or frame.duplicated(["game_id", "athlete_id"]).any():
        return empty_detail, empty_summary
    frame["local_game_date"] = (
        frame["game_date"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    name_col = next(
        (x for x in ("athlete_display_name", "player_name") if x in frame.columns),
        None,
    )
    rows = []
    for (athlete_id, team_id), group in frame.groupby(["athlete_id", "team_id"], sort=False):
        group = group.sort_values(["local_game_date", "game_date", "game_id"], kind="stable")
        records = group.to_dict("records")
        for target in records:
            prior = [
                row for row in records
                if row["local_game_date"] < target["local_game_date"]
            ]
            if len(prior) < minimum_prior_games:
                continue
            prior_minutes = pd.Series([float(row["minutes"]) for row in prior])
            recent = prior_minutes.tail(5)
            rows.append({
                "game_id": str(target["game_id"]),
                "game_date": target["local_game_date"],
                "athlete_id": str(athlete_id),
                "team_id": str(team_id),
                "player_name": str(target.get(name_col) or "") if name_col else "",
                "prior_games": int(len(prior)),
                "last5_games": int(len(recent)),
                "actual_minutes": float(target["minutes"]),
                "season_average_minutes": float(prior_minutes.mean()),
                "last5_average_minutes": float(recent.mean()),
                "cutoff_basis": "STRICT_PRIOR_EASTERN_GAME_DATE; SAME_DAY_EXCLUDED",
            })
    detail = pd.DataFrame(rows, columns=detail_columns)
    if detail.empty:
        return empty_detail, empty_summary
    summaries = []
    for baseline, prediction_column in (
        ("season_to_date_mean", "season_average_minutes"),
        ("last_five_games_mean", "last5_average_minutes"),
    ):
        error = detail[prediction_column] - detail["actual_minutes"]
        absolute = error.abs()
        summaries.append({
            "baseline": baseline,
            "observations": int(len(detail)),
            "unique_players": int(detail["athlete_id"].nunique()),
            "unique_target_games": int(detail["game_id"].nunique()),
            "mae_minutes": round(float(absolute.mean()), 3),
            "median_absolute_error_minutes": round(float(absolute.median()), 3),
            "rmse_minutes": round(math.sqrt(float((error ** 2).mean())), 3),
            "bias_minutes": round(float(error.mean()), 3),
            "mean_actual_minutes": round(float(detail["actual_minutes"].mean()), 3),
            "mean_predicted_minutes": round(float(detail[prediction_column].mean()), 3),
            "status": (
                "INSUFFICIENT_SAMPLE"
                if len(detail) < minimum_review_rows else "EXPLORATORY_EVALUATION_ONLY"
            ),
            "parameter_fitting": False,
            "cutoff_basis": "STRICT_PRIOR_EASTERN_GAME_DATE; SAME_DAY_EXCLUDED; NOT_TIMESTAMPED_ASOF",
        })
    return detail, pd.DataFrame(summaries, columns=summary_columns)

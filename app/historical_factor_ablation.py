"""Leakage-safe historical ablation of the V2 Four-Factor matchup adjustment."""
from pathlib import Path

import numpy as np
import pandas as pd

from app.ratings_history import _game_tip_utc
from collectors.espn_player_box import build_team_four_factors
from models.projection import _four_factor_efficiency_adjustment, _norm_team


def _metrics(frame: pd.DataFrame, predicted: str, actual: str) -> dict:
    if frame.empty:
        return {"games": 0, "mae": None, "rmse": None, "bias": None, "winner_accuracy_pct": None}
    error = pd.to_numeric(frame[predicted], errors="coerce") - pd.to_numeric(frame[actual], errors="coerce")
    error = error.replace([np.inf, -np.inf], np.nan).dropna()
    if error.empty:
        return {"games": 0, "mae": None, "rmse": None, "bias": None, "winner_accuracy_pct": None}
    winners = (
        np.sign(pd.to_numeric(frame.loc[error.index, predicted], errors="coerce"))
        == np.sign(pd.to_numeric(frame.loc[error.index, actual], errors="coerce"))
    )
    return {
        "games": int(len(error)),
        "mae": round(float(error.abs().mean()), 3),
        "rmse": round(float(np.sqrt((error ** 2).mean())), 3),
        "bias": round(float(error.mean()), 3),
        "winner_accuracy_pct": round(float(winners.mean() * 100.0), 1),
    }



def _date_block_bootstrap_mean_ci(values, dates, confidence=0.95, iterations=5000, seed=20261220):
    """Bootstrap paired error deltas by target date, retaining same-day game clusters."""
    frame = pd.DataFrame({
        "value": pd.to_numeric(pd.Series(values), errors="coerce"),
        "date": pd.Series(dates).astype("string"),
    }).replace([np.inf, -np.inf], np.nan).dropna()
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
    for i in range(len(estimates)):
        sampled = rng.integers(0, n_dates, size=n_dates)
        block_values = [groups[index] for index in sampled]
        estimates[i] = np.concatenate(block_values).mean()
    alpha = (1.0 - confidence) / 2.0
    low, high = np.quantile(estimates, [alpha, 1.0 - alpha])
    return {
        "games": int(len(frame)), "dates": n_dates, "mean": round(mean, 6),
        "ci_low": round(float(low), 6), "ci_high": round(float(high), 6),
    }


def _v5_output_cohort_diagnostics(results: pd.DataFrame) -> dict:
    """Score V5 on independent output cohorts with target-date-clustered uncertainty."""
    margin_rows = results[results["v5_margin_status"].eq("APPLIED")]
    total_rows = results[results["v5_total_status"].eq("APPLIED")]
    paired_rows = results[results["v5_status"].eq("APPLIED")]
    margin_base_delta = margin_rows["v5_margin_abs_error"] - margin_rows["base_v2_margin_abs_error"]
    total_base_delta = total_rows["v5_total_abs_error"] - total_rows["base_v2_total_abs_error"]
    margin_fixed_delta = margin_rows["v5_margin_abs_error"] - margin_rows["v2_four_factor_margin_abs_error"]
    total_fixed_delta = total_rows["v5_total_abs_error"] - total_rows["v2_four_factor_total_abs_error"]
    margin_ci = _date_block_bootstrap_mean_ci(margin_base_delta, margin_rows["date"], seed=20261221)
    total_ci = _date_block_bootstrap_mean_ci(total_base_delta, total_rows["date"], seed=20261222)
    margin_fixed_ci = _date_block_bootstrap_mean_ci(margin_fixed_delta, margin_rows["date"], seed=20261223)
    total_fixed_ci = _date_block_bootstrap_mean_ci(total_fixed_delta, total_rows["date"], seed=20261224)
    return {
        "v5_learned_four_factor_applied_games": int(len(paired_rows)),
        "v5_margin_evaluation_games": int(len(margin_rows)),
        "v5_total_evaluation_games": int(len(total_rows)),
        "v5_margin_applied_games": int(len(margin_rows)),
        "v5_total_applied_games": int(len(total_rows)),
        "v5_partial_applied_games": int(results["v5_status"].eq("PARTIAL").sum()),
        "v5_learned_margin_mae": round(float(margin_rows["v5_margin_abs_error"].mean()), 3) if len(margin_rows) else None,
        "v5_learned_total_mae": round(float(total_rows["v5_total_abs_error"].mean()), 3) if len(total_rows) else None,
        "v5_margin_mae_delta_vs_v2_four_factor_fixed_weights": round(float(margin_fixed_delta.mean()), 3) if len(margin_rows) else None,
        "v5_total_mae_delta_vs_v2_four_factor_fixed_weights": round(float(total_fixed_delta.mean()), 3) if len(total_rows) else None,
        "v5_margin_fixed_weights_delta_ci95_low": margin_fixed_ci["ci_low"],
        "v5_margin_fixed_weights_delta_ci95_high": margin_fixed_ci["ci_high"],
        "v5_total_fixed_weights_delta_ci95_low": total_fixed_ci["ci_low"],
        "v5_total_fixed_weights_delta_ci95_high": total_fixed_ci["ci_high"],
        "v5_margin_mae_delta_vs_v2_base": round(float(margin_base_delta.mean()), 3) if len(margin_rows) else None,
        "v5_total_mae_delta_vs_v2_base": round(float(total_base_delta.mean()), 3) if len(total_rows) else None,
        "v5_margin_delta_ci95_low": margin_ci["ci_low"],
        "v5_margin_delta_ci95_high": margin_ci["ci_high"],
        "v5_total_delta_ci95_low": total_ci["ci_low"],
        "v5_total_delta_ci95_high": total_ci["ci_high"],
        "v5_margin_bootstrap_dates": margin_ci["dates"],
        "v5_total_bootstrap_dates": total_ci["dates"],
        "v5_margin_fixed_weights_bootstrap_dates": margin_fixed_ci["dates"],
        "v5_total_fixed_weights_bootstrap_dates": total_fixed_ci["dates"],
        "v5_uncertainty_method": "paired target-Eastern-date cluster bootstrap; resample dates with all eligible games retained within each sampled date",
    }



def _v6_output_cohort_diagnostics(results: pd.DataFrame) -> dict:
    """Score V6 on independent cohorts; compare V6/V5 only where both applied."""
    margin_rows = results[results["v6_margin_status"].eq("APPLIED")]
    total_rows = results[results["v6_total_status"].eq("APPLIED")]
    margin_base_delta = margin_rows["v6_margin_abs_error"] - margin_rows["base_v2_margin_abs_error"]
    total_base_delta = total_rows["v6_total_abs_error"] - total_rows["base_v2_total_abs_error"]

    # Head-to-head comparisons must use identical games with valid predictions
    # from both learners. Do not treat V5 fallback/base predictions as V5 output.
    margin_v5_rows = results[
        results["v6_margin_status"].eq("APPLIED")
        & results["v5_margin_status"].eq("APPLIED")
    ]
    total_v5_rows = results[
        results["v6_total_status"].eq("APPLIED")
        & results["v5_total_status"].eq("APPLIED")
    ]
    margin_v5_delta = margin_v5_rows["v6_margin_abs_error"] - margin_v5_rows["v5_margin_abs_error"]
    total_v5_delta = total_v5_rows["v6_total_abs_error"] - total_v5_rows["v5_total_abs_error"]

    margin_base_ci = _date_block_bootstrap_mean_ci(margin_base_delta, margin_rows["date"], seed=20261231)
    total_base_ci = _date_block_bootstrap_mean_ci(total_base_delta, total_rows["date"], seed=20270101)
    margin_v5_ci = _date_block_bootstrap_mean_ci(margin_v5_delta, margin_v5_rows["date"], seed=20270102)
    total_v5_ci = _date_block_bootstrap_mean_ci(total_v5_delta, total_v5_rows["date"], seed=20270103)
    return {
        "v6_margin_evaluation_games": int(len(margin_rows)),
        "v6_total_evaluation_games": int(len(total_rows)),
        "v6_margin_applied_games": int(len(margin_rows)),
        "v6_total_applied_games": int(len(total_rows)),
        "v6_partial_applied_games": int(results["v6_status"].eq("PARTIAL").sum()),
        "v6_margin_mae": round(float(margin_rows["v6_margin_abs_error"].mean()), 3) if len(margin_rows) else None,
        "v6_total_mae": round(float(total_rows["v6_total_abs_error"].mean()), 3) if len(total_rows) else None,
        "v6_margin_mae_delta_vs_v2_base": round(float(margin_base_delta.mean()), 3) if len(margin_rows) else None,
        "v6_total_mae_delta_vs_v2_base": round(float(total_base_delta.mean()), 3) if len(total_rows) else None,
        "v6_margin_base_delta_ci95_low": margin_base_ci["ci_low"],
        "v6_margin_base_delta_ci95_high": margin_base_ci["ci_high"],
        "v6_total_base_delta_ci95_low": total_base_ci["ci_low"],
        "v6_total_base_delta_ci95_high": total_base_ci["ci_high"],
        "v6_margin_v5_comparable_games": int(len(margin_v5_rows)),
        "v6_total_v5_comparable_games": int(len(total_v5_rows)),
        "v6_margin_mae_delta_vs_v5_fixed_alpha": round(float(margin_v5_delta.mean()), 3) if len(margin_v5_rows) else None,
        "v6_total_mae_delta_vs_v5_fixed_alpha": round(float(total_v5_delta.mean()), 3) if len(total_v5_rows) else None,
        "v6_margin_v5_delta_ci95_low": margin_v5_ci["ci_low"],
        "v6_margin_v5_delta_ci95_high": margin_v5_ci["ci_high"],
        "v6_total_v5_delta_ci95_low": total_v5_ci["ci_low"],
        "v6_total_v5_delta_ci95_high": total_v5_ci["ci_high"],
        "v6_margin_bootstrap_dates": margin_base_ci["dates"],
        "v6_total_bootstrap_dates": total_base_ci["dates"],
        "v6_margin_v5_bootstrap_dates": margin_v5_ci["dates"],
        "v6_total_v5_bootstrap_dates": total_v5_ci["dates"],
        "v6_uncertainty_method": "paired target-Eastern-date cluster bootstrap; V6/V5 head-to-head uses intersection of both APPLIED cohorts",
        "v6_selected_margin_alpha_median": round(float(margin_rows["v6_margin_alpha"].median()), 3) if len(margin_rows) else None,
        "v6_selected_total_alpha_median": round(float(total_rows["v6_total_alpha"].median()), 3) if len(total_rows) else None,
    }


def evaluate_historical_four_factor_ablation(
    backtest_rows: pd.DataFrame,
    team_box_path: Path,
    season: int,
    minimum_games: int = 2,
) -> tuple[pd.DataFrame, dict]:
    """Apply historical pre-tip ESPN Four Factors to already-saved V2 projections.

    This does not reconstruct Torvik ratings. It isolates the V2 Four-Factor
    adjustment by applying each game's own prior-to-tip team-factor snapshot to
    the stored interaction-only V2 projection. The same base projection, games,
    prices and outcomes are held fixed; only the matchup factor adjustment moves.
    """
    empty = pd.DataFrame()
    if backtest_rows is None or backtest_rows.empty or not Path(team_box_path).exists():
        return empty, {"status": "NO_DATA", "games": 0, "missing_factor_snapshots": 0}
    raw = pd.read_csv(team_box_path)
    if raw.empty:
        return empty, {"status": "NO_DATA", "games": 0, "missing_factor_snapshots": 0}

    required = {
        "home_team_result", "away_team_result", "date_result", "tip_time_result",
        "v2_projected_margin_home", "v2_projected_total", "v2_projected_pace",
        "actual_margin_home", "actual_total",
        "projected_margin_home", "projected_total",
    }
    missing = required - set(backtest_rows.columns)
    if missing:
        return empty, {
            "status": "INVALID_BACKTEST_SCHEMA", "games": 0,
            "missing_factor_snapshots": 0, "missing_columns": sorted(missing),
        }

    rows = []
    missing_factor_snapshots = 0
    invalid_tips = 0
    already_adjusted = 0
    missing_v2_projection_rows = 0
    invalid_projection_rows = 0
    for game in backtest_rows.to_dict("records"):
        model_name = str(game.get("v2_model", "")).lower()
        if "four_factor" in model_name:
            already_adjusted += 1
            continue
        tip = _game_tip_utc(game.get("date_result"), game.get("tip_time_result"))
        if pd.isna(tip):
            invalid_tips += 1
            continue
        try:
            factors = build_team_four_factors(
                raw, int(season), as_of=tip.to_pydatetime(),
                minimum_games=minimum_games, exclude_same_eastern_day=True,
            )
        except Exception:
            missing_factor_snapshots += 1
            continue
        factor_lookup = {
            _norm_team(row.get("team", "")): row
            for row in factors.to_dict("records")
            if _norm_team(row.get("team", ""))
        }
        home_factor = factor_lookup.get(_norm_team(game.get("home_team_result", "")))
        away_factor = factor_lookup.get(_norm_team(game.get("away_team_result", "")))
        if home_factor is None or away_factor is None:
            missing_factor_snapshots += 1
            continue
        home_adjustment = _four_factor_efficiency_adjustment(home_factor, away_factor)
        away_adjustment = _four_factor_efficiency_adjustment(away_factor, home_factor)
        try:
            pace = float(game["v2_projected_pace"])
            base_margin = float(game["v2_projected_margin_home"])
            base_total = float(game["v2_projected_total"])
            actual_margin = float(game["actual_margin_home"])
            actual_total = float(game["actual_total"])
        except (TypeError, ValueError):
            missing_v2_projection_rows += 1
            continue
        if (
            not np.isfinite([pace, base_margin, base_total, actual_margin, actual_total]).all()
            or pace <= 0
        ):
            invalid_projection_rows += 1
            continue
        if home_adjustment is None or away_adjustment is None:
            missing_factor_snapshots += 1
            continue
        home_delta = pace * home_adjustment / 100.0
        away_delta = pace * away_adjustment / 100.0
        adjusted_margin = base_margin + home_delta - away_delta
        adjusted_total = base_total + home_delta + away_delta
        home_features = {
            "efg": (float(home_factor["efg_pct"]) + float(away_factor["efg_pct_def"])) / 2.0 - 50.0,
            "turnover": 18.0 - (float(home_factor["to_pct"]) + float(away_factor["to_pct_def"])) / 2.0,
            "rebound": (float(home_factor["or_pct"]) + (100.0 - float(away_factor["dr_pct"]))) / 2.0 - 30.0,
            "free_throw": (float(home_factor["ftr"]) + float(away_factor["ftr_def"])) / 2.0 - 0.30,
        }
        away_features = {
            "efg": (float(away_factor["efg_pct"]) + float(home_factor["efg_pct_def"])) / 2.0 - 50.0,
            "turnover": 18.0 - (float(away_factor["to_pct"]) + float(home_factor["to_pct_def"])) / 2.0,
            "rebound": (float(away_factor["or_pct"]) + (100.0 - float(home_factor["dr_pct"]))) / 2.0 - 30.0,
            "free_throw": (float(away_factor["ftr"]) + float(home_factor["ftr_def"])) / 2.0 - 0.30,
        }
        rows.append({
            "game_id": game.get("game_id"),
            "date": game.get("date_result"),
            "season": int(season),
            "tip_time": game.get("tip_time_result"),
            "tip_time_utc": tip.isoformat(),
            "home_team": game.get("home_team_result"),
            "away_team": game.get("away_team_result"),
            "home_factor_games": home_factor.get("games_played"),
            "away_factor_games": away_factor.get("games_played"),
            "home_factor_adjustment_per100": round(float(home_adjustment), 4),
            "away_factor_adjustment_per100": round(float(away_adjustment), 4),
            "ff_efg_margin_advantage": home_features["efg"] - away_features["efg"],
            "ff_turnover_margin_advantage": home_features["turnover"] - away_features["turnover"],
            "ff_rebound_margin_advantage": home_features["rebound"] - away_features["rebound"],
            "ff_free_throw_margin_advantage": home_features["free_throw"] - away_features["free_throw"],
            "ff_efg_total_opportunity": home_features["efg"] + away_features["efg"],
            "ff_turnover_total_opportunity": home_features["turnover"] + away_features["turnover"],
            "ff_rebound_total_opportunity": home_features["rebound"] + away_features["rebound"],
            "ff_free_throw_total_opportunity": home_features["free_throw"] + away_features["free_throw"],
            "v1_projected_margin_home": float(game["projected_margin_home"]),
            "v1_projected_total": float(game["projected_total"]),
            "base_v2_projected_margin": base_margin,
            "base_v2_projected_total": base_total,
            "v2_four_factor_projected_margin": round(adjusted_margin, 3),
            "v2_four_factor_projected_total": round(adjusted_total, 3),
            "actual_margin_home": actual_margin,
            "actual_total": actual_total,
            "v1_margin_abs_error": abs(float(game["projected_margin_home"]) - actual_margin),
            "v1_total_abs_error": abs(float(game["projected_total"]) - actual_total),
            "base_v2_margin_abs_error": abs(base_margin - actual_margin),
            "base_v2_total_abs_error": abs(base_total - actual_total),
            "v2_four_factor_margin_abs_error": abs(adjusted_margin - actual_margin),
            "v2_four_factor_total_abs_error": abs(adjusted_total - actual_total),
        })

    results = pd.DataFrame(rows)
    if not results.empty:
        from models.learned_factors import apply_walk_forward_learned_four_factors
        from models.adaptive_learned_factors import apply_walk_forward_adaptive_four_factors
        results = apply_walk_forward_learned_four_factors(
            results, minimum_prior_games=150, alpha=25.0
        )
        results = apply_walk_forward_adaptive_four_factors(
            results, minimum_prior_games=150, minimum_tuning_training_games=100,
            minimum_validation_dates=3,
        )
    games = len(results)
    if games:
        margin_delta = (
            results["v2_four_factor_margin_abs_error"]
            - results["base_v2_margin_abs_error"]
        )
        total_delta = (
            results["v2_four_factor_total_abs_error"]
            - results["base_v2_total_abs_error"]
        )
        # Same-date games are correlated; resample target Eastern dates as clusters.
        margin_ci = _date_block_bootstrap_mean_ci(
            margin_delta, results["date"], seed=20261207
        )
        total_ci = _date_block_bootstrap_mean_ci(
            total_delta, results["date"], seed=20261208
        )
        v1_margin_mae = float(results["v1_margin_abs_error"].mean())
        v1_total_mae = float(results["v1_total_abs_error"].mean())
        v2ff_margin_delta_v1 = results["v2_four_factor_margin_abs_error"] - results["v1_margin_abs_error"]
        v2ff_total_delta_v1 = results["v2_four_factor_total_abs_error"] - results["v1_total_abs_error"]
        v1_margin_ci = _date_block_bootstrap_mean_ci(
            v2ff_margin_delta_v1, results["date"], seed=20261209
        )
        v1_total_ci = _date_block_bootstrap_mean_ci(
            v2ff_total_delta_v1, results["date"], seed=20261210
        )
        v5_diagnostics = _v5_output_cohort_diagnostics(results)
        v6_diagnostics = _v6_output_cohort_diagnostics(results)
        summary = {
            "status": "INSUFFICIENT_SAMPLE" if games < 100 else "EVALUATION_ONLY",
            "games": games,
            "missing_factor_snapshots": int(missing_factor_snapshots),
            "missing_v2_projection_rows": int(missing_v2_projection_rows),
            "invalid_projection_rows": int(invalid_projection_rows),
            "invalid_tip_rows": int(invalid_tips),
            "already_four_factor_adjusted_rows_skipped": int(already_adjusted),
            "v1_margin_mae_same_games": round(v1_margin_mae, 3),
            "v1_total_mae_same_games": round(v1_total_mae, 3),
            "v2_interaction_margin_mae": round(float(results["base_v2_margin_abs_error"].mean()), 3),
            "v2_interaction_total_mae": round(float(results["base_v2_total_abs_error"].mean()), 3),
            "v2_four_factor_margin_mae": round(float(results["v2_four_factor_margin_abs_error"].mean()), 3),
            "v2_four_factor_total_mae": round(float(results["v2_four_factor_total_abs_error"].mean()), 3),
            "four_factor_margin_mae_delta_vs_interaction": round(float(margin_delta.mean()), 3),
            "four_factor_total_mae_delta_vs_interaction": round(float(total_delta.mean()), 3),
            "four_factor_margin_delta_ci95_low": margin_ci["ci_low"],
            "four_factor_margin_delta_ci95_high": margin_ci["ci_high"],
            "four_factor_margin_bootstrap_dates": margin_ci["dates"],
            "four_factor_total_delta_ci95_low": total_ci["ci_low"],
            "four_factor_total_delta_ci95_high": total_ci["ci_high"],
            "four_factor_total_bootstrap_dates": total_ci["dates"],
            "v2_four_factor_margin_mae_delta_vs_v1": round(float(v2ff_margin_delta_v1.mean()), 3),
            "v2_four_factor_total_mae_delta_vs_v1": round(float(v2ff_total_delta_v1.mean()), 3),
            "v2_four_factor_margin_delta_vs_v1_ci95_low": v1_margin_ci["ci_low"],
            "v2_four_factor_margin_delta_vs_v1_ci95_high": v1_margin_ci["ci_high"],
            "v2_four_factor_total_delta_vs_v1_ci95_low": v1_total_ci["ci_low"],
            "v2_four_factor_total_delta_vs_v1_ci95_high": v1_total_ci["ci_high"],
            "v2_four_factor_margin_vs_v1_bootstrap_dates": v1_margin_ci["dates"],
            "v2_four_factor_total_vs_v1_bootstrap_dates": v1_total_ci["dates"],
            "base_factor_uncertainty_method": "paired target-Eastern-date cluster bootstrap; one-date cohorts report point estimates without confidence intervals",
            "v2_four_factor_margin_better_than_v1_games": int((v2ff_margin_delta_v1 < 0).sum()),
            "v2_four_factor_total_better_than_v1_games": int((v2ff_total_delta_v1 < 0).sum()),
            "four_factor_margin_better_games": int((margin_delta < 0).sum()),
            "four_factor_total_better_games": int((total_delta < 0).sum()),
            "snapshot_policy": "prior_eastern_calendar_day_only",
            "minimum_prior_games_per_team": int(minimum_games),
            "feature_source": "ESPN team-game box scores via SportsDataverse",
            "feature_adjustment_only": True,
            "same_day_games_excluded": True,
            "v2_fixed_parameter_fitting": False,
            "v5_parameter_fitting": True,
            "v5_training_policy": "expanding same-season prior dates only; same-day outcomes excluded",
            **v5_diagnostics,
            **v6_diagnostics,
            "v5_status": "SHADOW_ONLY; learned residual weights; same-season prior dates only; 150-game minimum; ridge alpha 25",
            "v6_status": "SHADOW_ONLY; adaptive ridge alpha selected on trailing chronological validation dates; no production use",
            "betting_roi_claimed": False,
        }
    else:
        summary = {
            "status": "NO_ELIGIBLE_GAMES",
            "games": 0,
            "missing_factor_snapshots": int(missing_factor_snapshots),
            "invalid_tip_rows": int(invalid_tips),
            "already_four_factor_adjusted_rows_skipped": int(already_adjusted),
            "snapshot_policy": "prior_eastern_calendar_day_only",
            "same_day_games_excluded": True,
            "minimum_prior_games_per_team": int(minimum_games),
            "feature_source": "ESPN team-game box scores via SportsDataverse",
            "parameter_fitting": False,
            "betting_roi_claimed": False,
        }
    return results if games else empty, summary

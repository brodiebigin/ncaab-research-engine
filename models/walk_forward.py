"""Leakage-safe, season-specific ridge calibration for shadow model V4."""
import numpy as np
import pandas as pd


def _ridge_predict(train_x, train_y, test_x, alpha=25.0):
    """Fit standardized ridge regression with an unpenalized intercept."""
    x = np.asarray(train_x, dtype=float)
    y = np.asarray(train_y, dtype=float)
    xt = np.asarray(test_x, dtype=float)
    if x.ndim != 2 or xt.ndim != 2 or x.shape[1] != xt.shape[1]:
        raise ValueError("Ridge feature matrices must be two-dimensional and aligned")
    if len(x) != len(y) or len(x) < 2:
        raise ValueError("Ridge training arrays have insufficient or mismatched rows")
    if not np.isfinite(x).all() or not np.isfinite(y).all() or not np.isfinite(xt).all():
        raise ValueError("Ridge training and prediction arrays must be finite")
    if alpha < 0:
        raise ValueError("Ridge alpha cannot be negative")

    x_mean = x.mean(axis=0)
    x_scale = x.std(axis=0)
    x_scale[x_scale < 1e-8] = 1.0
    y_mean = float(y.mean())
    z = (x - x_mean) / x_scale
    z_test = (xt - x_mean) / x_scale
    gram = z.T @ z + float(alpha) * np.eye(z.shape[1])
    weights = np.linalg.solve(gram, z.T @ (y - y_mean))
    return y_mean + z_test @ weights


def apply_walk_forward_ridge_calibration(
    results: pd.DataFrame,
    minimum_prior_games: int = 150,
    alpha: float = 25.0,
    margin_column: str = "projected_margin_home",
    total_column: str = "projected_total",
) -> pd.DataFrame:
    """Evaluate V4 margin/total ridge calibration using only earlier same-season dates.

    The small, fixed feature set is the selected baseline margin/total projection,
    projected pace, and venue indicator. The input columns may be V1 or V2
    Challenger projections, allowing a fair same-cohort comparison. Training is
    expanding-window and season-specific. Same-day and future outcomes are never
    used. The output is diagnostic only.
    """
    if results is None or results.empty:
        return results.copy() if isinstance(results, pd.DataFrame) else pd.DataFrame()
    required = {
        "date", "season", margin_column, total_column,
        "projected_pace", "neutral_site", "actual_margin_home", "actual_total",
    }
    missing = required - set(results.columns)
    if missing:
        raise ValueError(f"Missing V4 ridge calibration columns: {sorted(missing)}")
    if minimum_prior_games < 2 or alpha < 0:
        raise ValueError("Invalid V4 ridge calibration training configuration")

    frame = results.copy()
    frame["_v4_date"] = pd.to_datetime(frame["date"], errors="coerce")
    frame["_v4_season"] = pd.to_numeric(frame["season"], errors="coerce")
    frame["v4_ridge_training_games"] = 0
    frame["v4_ridge_margin"] = pd.to_numeric(frame[margin_column], errors="coerce")
    frame["v4_ridge_total"] = pd.to_numeric(frame[total_column], errors="coerce")
    frame["v4_ridge_status"] = "INSUFFICIENT_PRIOR_GAMES"

    for season in sorted(frame["_v4_season"].dropna().unique()):
        season_rows = frame[frame["_v4_season"].eq(season)]
        for game_date in sorted(season_rows["_v4_date"].dropna().unique()):
            prior = season_rows[season_rows["_v4_date"] < game_date].copy()
            current_idx = frame.index[
                frame["_v4_season"].eq(season) & frame["_v4_date"].eq(game_date)
            ]
            feature_columns = [margin_column, "projected_pace", "neutral_site"]
            x_prior = prior[feature_columns].apply(pd.to_numeric, errors="coerce")
            y_margin = pd.to_numeric(prior["actual_margin_home"], errors="coerce")
            y_total = pd.to_numeric(prior["actual_total"], errors="coerce")
            valid = x_prior.notna().all(axis=1) & y_margin.notna() & y_total.notna()
            prior = prior.loc[valid]
            x_prior = x_prior.loc[valid].to_numpy(dtype=float)
            y_margin = y_margin.loc[valid].to_numpy(dtype=float)
            y_total = y_total.loc[valid].to_numpy(dtype=float)
            n = len(prior)
            frame.loc[current_idx, "v4_ridge_training_games"] = n
            if n < minimum_prior_games:
                continue

            x_current = frame.loc[current_idx, feature_columns].apply(
                pd.to_numeric, errors="coerce"
            )
            valid_current = x_current.notna().all(axis=1)
            if not valid_current.any():
                frame.loc[current_idx, "v4_ridge_status"] = "INVALID_CURRENT_FEATURES"
                continue
            test_x = x_current.loc[valid_current].to_numpy(dtype=float)
            margin_predictions = _ridge_predict(x_prior, y_margin, test_x, alpha=alpha)
            # Total uses the same feature set but swaps the first feature to the
            # baseline total; this keeps the two target models independently fit.
            x_total_prior = x_prior.copy()
            x_total_prior[:, 0] = pd.to_numeric(
                prior[total_column], errors="coerce"
            ).to_numpy(dtype=float)
            x_total_current = test_x.copy()
            x_total_current[:, 0] = pd.to_numeric(
                frame.loc[current_idx[valid_current], total_column], errors="coerce"
            ).to_numpy(dtype=float)
            total_predictions = _ridge_predict(
                x_total_prior, y_total, x_total_current, alpha=alpha
            )
            valid_idx = x_current.index[valid_current]
            frame.loc[valid_idx, "v4_ridge_margin"] = margin_predictions
            frame.loc[valid_idx, "v4_ridge_total"] = total_predictions
            frame.loc[valid_idx, "v4_ridge_status"] = "APPLIED"

    frame["v4_ridge_margin_abs_error"] = (
        pd.to_numeric(frame["v4_ridge_margin"], errors="coerce")
        - pd.to_numeric(frame["actual_margin_home"], errors="coerce")
    ).abs()
    frame["v4_ridge_total_abs_error"] = (
        pd.to_numeric(frame["v4_ridge_total"], errors="coerce")
        - pd.to_numeric(frame["actual_total"], errors="coerce")
    ).abs()
    return frame.drop(columns=["_v4_date", "_v4_season"])

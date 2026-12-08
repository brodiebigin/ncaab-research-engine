"""Shadow V6: chronologically tuned ridge shrinkage for Four-Factor residuals.

Hyperparameters are selected only from earlier target dates using a nested
walk-forward validation split. This module never changes V1/V2/V5 production
predictions or wager eligibility.
"""
import math

import numpy as np
import pandas as pd

from models.learned_factors import (
    MARGIN_FEATURES,
    TOTAL_FEATURES,
    _ridge_residual,
)


DEFAULT_ALPHA_GRID = (5.0, 25.0, 100.0)


def _select_alpha_walk_forward(
    features: pd.DataFrame,
    residuals: pd.Series,
    dates: pd.Series,
    alpha_grid=DEFAULT_ALPHA_GRID,
    minimum_training_games: int = 100,
    minimum_validation_dates: int = 3,
    validation_fraction: float = 0.20,
) -> dict:
    """Choose ridge alpha on a trailing chronological validation window.

    Every validation date is predicted using only rows from strictly earlier
    dates. All games on a date are held out together. A deterministic tie-break
    favors stronger regularization.
    """
    grid = sorted({float(a) for a in alpha_grid if np.isfinite(a) and float(a) >= 0})
    if not grid:
        raise ValueError("alpha_grid must contain at least one finite nonnegative value")
    if minimum_training_games < 2 or minimum_validation_dates < 2:
        raise ValueError("invalid nested validation minimums")
    if not 0 < validation_fraction < 0.5:
        raise ValueError("validation_fraction must be between 0 and 0.5")

    frame = features.copy()
    frame["_date"] = pd.to_datetime(pd.Series(dates, index=frame.index), errors="coerce")
    frame["_residual"] = pd.to_numeric(pd.Series(residuals, index=frame.index), errors="coerce")
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna(
        subset=list(features.columns) + ["_date", "_residual"]
    ).sort_values(["_date"], kind="stable")
    unique_dates = sorted(frame["_date"].unique())
    n_validation_dates = max(minimum_validation_dates, int(math.ceil(len(unique_dates) * validation_fraction)))
    if len(unique_dates) <= n_validation_dates:
        return {"status": "INSUFFICIENT_VALIDATION_DATES", "alpha": None, "validation_games": 0, "validation_dates": 0}

    validation_dates = unique_dates[-n_validation_dates:]
    validation_start = validation_dates[0]
    pre_validation = frame[frame["_date"] < validation_start]
    if len(pre_validation) < minimum_training_games:
        return {"status": "INSUFFICIENT_TUNING_TRAINING_GAMES", "alpha": None, "validation_games": 0, "validation_dates": 0}

    losses = {alpha: [] for alpha in grid}
    scored_dates = set()
    for target_date in validation_dates:
        train = frame[frame["_date"] < target_date]
        test = frame[frame["_date"].eq(target_date)]
        if len(train) < minimum_training_games or test.empty:
            continue
        x_train = train[list(features.columns)].to_numpy(dtype=float)
        y_train = train["_residual"].to_numpy(dtype=float)
        x_test = test[list(features.columns)].to_numpy(dtype=float)
        y_test = test["_residual"].to_numpy(dtype=float)
        for alpha in grid:
            prediction = _ridge_residual(x_train, y_train, x_test, alpha)
            losses[alpha].extend(np.abs(prediction - y_test).tolist())
        scored_dates.add(target_date)

    eligible = {alpha: float(np.mean(values)) for alpha, values in losses.items() if values}
    if len(scored_dates) < minimum_validation_dates or not eligible:
        return {
            "status": "INSUFFICIENT_VALIDATION_COHORT",
            "alpha": None,
            "validation_games": sum(len(v) for v in losses.values()) // len(grid),
            "validation_dates": len(scored_dates),
        }
    # Prefer higher alpha on exact ties to reduce variance.
    selected = min(eligible, key=lambda alpha: (eligible[alpha], -alpha))
    return {
        "status": "SELECTED",
        "alpha": float(selected),
        "validation_mae": round(eligible[selected], 6),
        "validation_games": len(losses[selected]),
        "validation_dates": len(scored_dates),
        "alpha_scores": {str(k): round(v, 6) for k, v in sorted(eligible.items())},
    }


def apply_walk_forward_adaptive_four_factors(
    frame: pd.DataFrame,
    minimum_prior_games: int = 150,
    minimum_tuning_training_games: int = 100,
    alpha_grid=DEFAULT_ALPHA_GRID,
    minimum_validation_dates: int = 3,
    validation_fraction: float = 0.20,
) -> pd.DataFrame:
    """Apply separate adaptive margin/total residual corrections, strictly OOS."""
    if frame is None or frame.empty:
        return frame.copy() if isinstance(frame, pd.DataFrame) else pd.DataFrame()
    required = {
        "date", "season", *MARGIN_FEATURES, *TOTAL_FEATURES,
        "base_v2_projected_margin", "base_v2_projected_total",
        "actual_margin_home", "actual_total",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing adaptive Four-Factor columns: {sorted(missing)}")
    if minimum_prior_games < 2:
        raise ValueError("minimum_prior_games must be at least 2")

    out = frame.copy()
    out["_v6_date"] = pd.to_datetime(out["date"], errors="coerce")
    out["_v6_season"] = pd.to_numeric(out["season"], errors="coerce")
    for field in (
        "v6_margin_training_games", "v6_total_training_games",
        "v6_margin_validation_games", "v6_total_validation_games",
        "v6_margin_validation_dates", "v6_total_validation_dates",
    ):
        out[field] = 0
    out["v6_margin_alpha"] = np.nan
    out["v6_total_alpha"] = np.nan
    out["v6_margin_correction"] = 0.0
    out["v6_total_correction"] = 0.0
    out["v6_learned_margin"] = pd.to_numeric(out["base_v2_projected_margin"], errors="coerce")
    out["v6_learned_total"] = pd.to_numeric(out["base_v2_projected_total"], errors="coerce")
    out["v6_margin_status"] = "INSUFFICIENT_PRIOR_GAMES"
    out["v6_total_status"] = "INSUFFICIENT_PRIOR_GAMES"
    out["v6_status"] = "INSUFFICIENT_PRIOR_GAMES"

    for season in sorted(out["_v6_season"].dropna().unique()):
        season_mask = out["_v6_season"].eq(season)
        season_rows = out.loc[season_mask]
        for target_date in sorted(season_rows["_v6_date"].dropna().unique()):
            current_mask = season_mask & out["_v6_date"].eq(target_date)
            prior = out.loc[season_mask & out["_v6_date"].lt(target_date)]
            for kind, feature_names, base_name, actual_name in (
                ("margin", MARGIN_FEATURES, "base_v2_projected_margin", "actual_margin_home"),
                ("total", TOTAL_FEATURES, "base_v2_projected_total", "actual_total"),
            ):
                x = prior[feature_names].apply(pd.to_numeric, errors="coerce")
                base = pd.to_numeric(prior[base_name], errors="coerce")
                actual = pd.to_numeric(prior[actual_name], errors="coerce")
                valid = x.notna().all(axis=1) & base.notna() & actual.notna()
                train_x = x.loc[valid]
                train_y = actual.loc[valid] - base.loc[valid]
                n_train = len(train_x)
                out.loc[current_mask, f"v6_{kind}_training_games"] = n_train
                if n_train < minimum_prior_games:
                    continue

                selection = _select_alpha_walk_forward(
                    train_x, train_y, prior.loc[valid, "_v6_date"],
                    alpha_grid=alpha_grid,
                    minimum_training_games=minimum_tuning_training_games,
                    minimum_validation_dates=minimum_validation_dates,
                    validation_fraction=validation_fraction,
                )
                out.loc[current_mask, f"v6_{kind}_validation_games"] = selection["validation_games"]
                out.loc[current_mask, f"v6_{kind}_validation_dates"] = selection["validation_dates"]
                if selection["status"] != "SELECTED":
                    out.loc[current_mask, f"v6_{kind}_status"] = selection["status"]
                    continue

                current_x = out.loc[current_mask, feature_names].apply(pd.to_numeric, errors="coerce")
                current_valid = current_x.notna().all(axis=1)
                if not current_valid.any():
                    out.loc[current_mask, f"v6_{kind}_status"] = "INVALID_CURRENT_FEATURES"
                    continue
                alpha = selection["alpha"]
                correction = _ridge_residual(
                    train_x.to_numpy(dtype=float), train_y.to_numpy(dtype=float),
                    current_x.loc[current_valid].to_numpy(dtype=float), alpha,
                )
                idx = current_x.index[current_valid]
                out.loc[idx, f"v6_{kind}_alpha"] = alpha
                out.loc[idx, f"v6_{kind}_correction"] = correction
                out.loc[idx, f"v6_learned_{kind}"] = (
                    pd.to_numeric(out.loc[idx, base_name], errors="coerce") + correction
                )
                out.loc[idx, f"v6_{kind}_status"] = "APPLIED"

            margin_ok = out.loc[current_mask, "v6_margin_status"].eq("APPLIED")
            total_ok = out.loc[current_mask, "v6_total_status"].eq("APPLIED")
            out.loc[current_mask, "v6_status"] = np.select(
                [margin_ok & total_ok, margin_ok | total_ok],
                ["APPLIED", "PARTIAL"], default="NOT_APPLIED",
            )

    out["v6_margin_abs_error"] = (
        pd.to_numeric(out["v6_learned_margin"], errors="coerce")
        - pd.to_numeric(out["actual_margin_home"], errors="coerce")
    ).abs()
    out["v6_total_abs_error"] = (
        pd.to_numeric(out["v6_learned_total"], errors="coerce")
        - pd.to_numeric(out["actual_total"], errors="coerce")
    ).abs()
    return out.drop(columns=["_v6_date", "_v6_season"])

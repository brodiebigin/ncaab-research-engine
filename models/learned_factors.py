"""Leakage-safe learned Four-Factor matchup residuals for shadow V5."""
import numpy as np
import pandas as pd

MARGIN_FEATURES = [
    "ff_efg_margin_advantage",
    "ff_turnover_margin_advantage",
    "ff_rebound_margin_advantage",
    "ff_free_throw_margin_advantage",
]
TOTAL_FEATURES = [
    "ff_efg_total_opportunity",
    "ff_turnover_total_opportunity",
    "ff_rebound_total_opportunity",
    "ff_free_throw_total_opportunity",
]


def _ridge_residual(train_x, train_y, test_x, alpha):
    x = np.asarray(train_x, dtype=float)
    y = np.asarray(train_y, dtype=float)
    xt = np.asarray(test_x, dtype=float)
    mean_x = x.mean(axis=0)
    scale_x = x.std(axis=0)
    scale_x[scale_x < 1e-8] = 1.0
    mean_y = float(y.mean())
    z = (x - mean_x) / scale_x
    zt = (xt - mean_x) / scale_x
    coef = np.linalg.solve(z.T @ z + alpha * np.eye(z.shape[1]), z.T @ (y - mean_y))
    return mean_y + zt @ coef


def apply_walk_forward_learned_four_factors(
    frame: pd.DataFrame,
    minimum_prior_games: int = 150,
    alpha: float = 25.0,
) -> pd.DataFrame:
    """Learn separate margin/total residual corrections from prior same-season games.

    Margin and total now have independent training eligibility masks and current
    feature checks. A missing total feature/outcome cannot discard a valid margin
    observation (or vice versa). Expanding windows use strictly earlier Eastern
    dates; all target-date games are scored together.
    """
    if frame is None or frame.empty:
        return frame.copy() if isinstance(frame, pd.DataFrame) else pd.DataFrame()
    required = {
        "date", "season", *MARGIN_FEATURES, *TOTAL_FEATURES,
        "base_v2_projected_margin", "base_v2_projected_total",
        "actual_margin_home", "actual_total",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing learned Four-Factor columns: {sorted(missing)}")
    if minimum_prior_games < 2 or alpha < 0:
        raise ValueError("Invalid learned Four-Factor training configuration")

    out = frame.copy()
    out["_v5_date"] = pd.to_datetime(out["date"], errors="coerce")
    out["_v5_season"] = pd.to_numeric(out["season"], errors="coerce")
    out["v5_training_games"] = 0  # compatibility: smaller of the two independent samples
    out["v5_margin_training_games"] = 0
    out["v5_total_training_games"] = 0
    out["v5_margin_correction"] = 0.0
    out["v5_total_correction"] = 0.0
    out["v5_learned_margin"] = pd.to_numeric(out["base_v2_projected_margin"], errors="coerce")
    out["v5_learned_total"] = pd.to_numeric(out["base_v2_projected_total"], errors="coerce")
    out["v5_margin_status"] = "INSUFFICIENT_PRIOR_GAMES"
    out["v5_total_status"] = "INSUFFICIENT_PRIOR_GAMES"
    out["v5_status"] = "INSUFFICIENT_PRIOR_GAMES"

    for season in sorted(out["_v5_season"].dropna().unique()):
        season_mask = out["_v5_season"].eq(season)
        season_rows = out.loc[season_mask]
        for target_date in sorted(season_rows["_v5_date"].dropna().unique()):
            current_mask = season_mask & out["_v5_date"].eq(target_date)
            prior = out.loc[season_mask & out["_v5_date"].lt(target_date)]

            margin_x = prior[MARGIN_FEATURES].apply(pd.to_numeric, errors="coerce")
            base_margin = pd.to_numeric(prior["base_v2_projected_margin"], errors="coerce")
            actual_margin = pd.to_numeric(prior["actual_margin_home"], errors="coerce")
            margin_valid = margin_x.notna().all(axis=1) & base_margin.notna() & actual_margin.notna()
            margin_x_train = margin_x.loc[margin_valid].to_numpy(dtype=float)
            margin_y_train = (actual_margin.loc[margin_valid] - base_margin.loc[margin_valid]).to_numpy(dtype=float)

            total_x = prior[TOTAL_FEATURES].apply(pd.to_numeric, errors="coerce")
            base_total = pd.to_numeric(prior["base_v2_projected_total"], errors="coerce")
            actual_total = pd.to_numeric(prior["actual_total"], errors="coerce")
            total_valid = total_x.notna().all(axis=1) & base_total.notna() & actual_total.notna()
            total_x_train = total_x.loc[total_valid].to_numpy(dtype=float)
            total_y_train = (actual_total.loc[total_valid] - base_total.loc[total_valid]).to_numpy(dtype=float)

            n_margin, n_total = len(margin_x_train), len(total_x_train)
            out.loc[current_mask, "v5_margin_training_games"] = n_margin
            out.loc[current_mask, "v5_total_training_games"] = n_total
            out.loc[current_mask, "v5_training_games"] = min(n_margin, n_total)

            current_margin_x = out.loc[current_mask, MARGIN_FEATURES].apply(pd.to_numeric, errors="coerce")
            valid_current_margin = current_margin_x.notna().all(axis=1)
            if n_margin >= minimum_prior_games and valid_current_margin.any():
                idx_margin = current_margin_x.index[valid_current_margin]
                correction = _ridge_residual(
                    margin_x_train, margin_y_train,
                    current_margin_x.loc[valid_current_margin].to_numpy(dtype=float), alpha,
                )
                out.loc[idx_margin, "v5_margin_correction"] = correction
                out.loc[idx_margin, "v5_learned_margin"] = (
                    pd.to_numeric(out.loc[idx_margin, "base_v2_projected_margin"], errors="coerce") + correction
                )
                out.loc[idx_margin, "v5_margin_status"] = "APPLIED"
            elif n_margin >= minimum_prior_games:
                out.loc[current_mask, "v5_margin_status"] = "INVALID_CURRENT_FEATURES"

            current_total_x = out.loc[current_mask, TOTAL_FEATURES].apply(pd.to_numeric, errors="coerce")
            valid_current_total = current_total_x.notna().all(axis=1)
            if n_total >= minimum_prior_games and valid_current_total.any():
                idx_total = current_total_x.index[valid_current_total]
                correction = _ridge_residual(
                    total_x_train, total_y_train,
                    current_total_x.loc[valid_current_total].to_numpy(dtype=float), alpha,
                )
                out.loc[idx_total, "v5_total_correction"] = correction
                out.loc[idx_total, "v5_learned_total"] = (
                    pd.to_numeric(out.loc[idx_total, "base_v2_projected_total"], errors="coerce") + correction
                )
                out.loc[idx_total, "v5_total_status"] = "APPLIED"
            elif n_total >= minimum_prior_games:
                out.loc[current_mask, "v5_total_status"] = "INVALID_CURRENT_FEATURES"

            margin_applied = out.loc[current_mask, "v5_margin_status"].eq("APPLIED")
            total_applied = out.loc[current_mask, "v5_total_status"].eq("APPLIED")
            out.loc[current_mask, "v5_status"] = np.select(
                [margin_applied & total_applied, margin_applied | total_applied],
                ["APPLIED", "PARTIAL"], default="INSUFFICIENT_PRIOR_GAMES",
            )

    out["v5_margin_abs_error"] = (
        pd.to_numeric(out["v5_learned_margin"], errors="coerce")
        - pd.to_numeric(out["actual_margin_home"], errors="coerce")
    ).abs()
    out["v5_total_abs_error"] = (
        pd.to_numeric(out["v5_learned_total"], errors="coerce")
        - pd.to_numeric(out["actual_total"], errors="coerce")
    ).abs()
    out["v5_base_margin_abs_error"] = (
        pd.to_numeric(out["base_v2_projected_margin"], errors="coerce")
        - pd.to_numeric(out["actual_margin_home"], errors="coerce")
    ).abs()
    out["v5_base_total_abs_error"] = (
        pd.to_numeric(out["base_v2_projected_total"], errors="coerce")
        - pd.to_numeric(out["actual_total"], errors="coerce")
    ).abs()
    out.attrs["v5_applied_games"] = int(out["v5_status"].eq("APPLIED").sum())
    out.attrs["v5_margin_applied_games"] = int(out["v5_margin_status"].eq("APPLIED").sum())
    out.attrs["v5_total_applied_games"] = int(out["v5_total_status"].eq("APPLIED").sum())
    return out.drop(columns=["_v5_date", "_v5_season"])

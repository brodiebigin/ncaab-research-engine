"""Leakage-safe reliability and proper-scoring diagnostics for pregame probabilities.

These summaries evaluate already-settled predictions. Logistic calibration
slope/intercept are diagnostic estimates only; no probability map is applied.
"""
import math
import pandas as pd


def _diagnostic_calibration_slope_intercept(probabilities, outcomes):
    """Estimate logistic calibration intercept/slope for diagnostics only."""
    x = [math.log(p / (1.0 - p)) for p in probabilities]
    y = [float(value) for value in outcomes]
    intercept, slope = 0.0, 1.0
    for _ in range(100):
        g0 = g1 = h00 = h01 = h11 = 0.0
        for xi, yi in zip(x, y):
            z = max(-30.0, min(30.0, intercept + slope * xi))
            fitted = 1.0 / (1.0 + math.exp(-z))
            weight = max(1e-12, fitted * (1.0 - fitted))
            residual = yi - fitted
            g0 += residual
            g1 += residual * xi
            h00 += weight
            h01 += weight * xi
            h11 += weight * xi * xi
        determinant = h00 * h11 - h01 * h01
        if determinant <= 1e-14:
            return None, None, "SINGULAR"
        delta0 = (g0 * h11 - g1 * h01) / determinant
        delta1 = (g1 * h00 - g0 * h01) / determinant
        intercept += delta0
        slope += delta1
        if not (math.isfinite(intercept) and math.isfinite(slope)):
            return None, None, "NON_FINITE"
        if max(abs(delta0), abs(delta1)) < 1e-8:
            return round(intercept, 6), round(slope, 6), "DIAGNOSTIC_ONLY"
    return round(intercept, 6), round(slope, 6), "NO_CONVERGENCE"


def build_calibration_diagnostics(
    detail: pd.DataFrame,
    period: str = "full_game",
    bin_count: int = 5,
    minimum_bin_sample: int = 20,
    minimum_group_sample: int = 100,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Build fixed-width reliability bins and proper-scoring summaries.

    Only settled binary outcomes are scored. Pushes, missing/non-finite values,
    and probabilities outside [0, 1] are excluded. Bins are fixed-width.
    Slope/intercept are estimated only with adequate sample and both outcomes;
    they are diagnostic statistics, never used to transform probabilities.
    """
    if bin_count < 1 or minimum_bin_sample < 1 or minimum_group_sample < 1:
        raise ValueError("bin_count and sample thresholds must be positive")
    bin_columns = [
        "period", "model_version", "market", "bin_index", "bin_lower",
        "bin_upper", "observations", "mean_predicted_probability",
        "observed_win_rate", "calibration_gap", "absolute_calibration_gap",
        "status",
    ]
    summary_columns = [
        "period", "model_version", "market", "observations", "wins", "losses",
        "mean_predicted_probability", "observed_win_rate",
        "calibration_in_large", "calibration_intercept", "calibration_slope",
        "slope_intercept_status", "brier_score", "log_loss",
        "expected_calibration_error", "maximum_bin_calibration_error",
        "populated_bins", "underpowered_bins", "bin_count",
        "minimum_bin_sample", "minimum_group_sample", "status",
        "parameter_fitting",
    ]
    empty_bins = pd.DataFrame(columns=bin_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    required = {"model_version", "market", "model_probability", "outcome"}
    if detail is None or detail.empty or not required.issubset(detail.columns):
        return empty_bins, empty_summary

    frame = detail.copy()
    frame["model_probability"] = pd.to_numeric(frame["model_probability"], errors="coerce")
    frame["outcome"] = pd.to_numeric(frame["outcome"], errors="coerce")
    frame = frame.dropna(subset=["model_version", "market", "model_probability", "outcome"])
    frame = frame[
        frame["model_probability"].between(0.0, 1.0)
        & frame["outcome"].isin([0.0, 1.0])
    ].copy()
    if frame.empty:
        return empty_bins, empty_summary

    frame["model_version"] = frame["model_version"].astype(str)
    frame["market"] = frame["market"].astype(str)
    frame["_bin"] = (frame["model_probability"] * bin_count).astype(int).clip(0, bin_count - 1)
    bin_rows, summary_rows = [], []
    for (model, market), group in frame.groupby(["model_version", "market"], sort=True):
        group_bins = []
        for bin_index, bin_group in group.groupby("_bin", sort=True):
            mean_probability = float(bin_group["model_probability"].mean())
            observed_rate = float(bin_group["outcome"].mean())
            gap = mean_probability - observed_rate
            row = {
                "period": period,
                "model_version": model,
                "market": market,
                "bin_index": int(bin_index),
                "bin_lower": round(bin_index / bin_count, 6),
                "bin_upper": round((bin_index + 1) / bin_count, 6),
                "observations": int(len(bin_group)),
                "mean_predicted_probability": round(mean_probability, 6),
                "observed_win_rate": round(observed_rate, 6),
                "calibration_gap": round(gap, 6),
                "absolute_calibration_gap": round(abs(gap), 6),
                "status": "LOW_SAMPLE" if len(bin_group) < minimum_bin_sample else "REVIEW_ONLY",
            }
            bin_rows.append(row)
            group_bins.append(row)

        n = len(group)
        outcomes = group["outcome"].astype(float)
        probabilities = group["model_probability"].astype(float).clip(1e-15, 1 - 1e-15)
        wins = int(outcomes.sum())
        losses = n - wins
        if n >= minimum_group_sample and wins > 0 and losses > 0:
            cal_intercept, cal_slope, slope_status = (
                _diagnostic_calibration_slope_intercept(probabilities.tolist(), outcomes.tolist())
            )
        elif n < minimum_group_sample:
            cal_intercept, cal_slope, slope_status = None, None, "INSUFFICIENT_SAMPLE"
        else:
            cal_intercept, cal_slope, slope_status = None, None, "SINGLE_OUTCOME_CLASS"

        weighted_error = sum(
            row["observations"] * row["absolute_calibration_gap"] for row in group_bins
        ) / n
        summary_rows.append({
            "period": period,
            "model_version": model,
            "market": market,
            "observations": n,
            "wins": wins,
            "losses": losses,
            "mean_predicted_probability": round(float(probabilities.mean()), 6),
            "observed_win_rate": round(float(outcomes.mean()), 6),
            "calibration_in_large": round(float(probabilities.mean() - outcomes.mean()), 6),
            "calibration_intercept": cal_intercept,
            "calibration_slope": cal_slope,
            "slope_intercept_status": slope_status,
            "brier_score": round(float(((probabilities - outcomes) ** 2).mean()), 6),
            "log_loss": round(float((-(outcomes * probabilities.map(math.log)
                                      + (1 - outcomes) * (1 - probabilities).map(math.log))).mean()), 6),
            "expected_calibration_error": round(weighted_error, 6),
            "maximum_bin_calibration_error": round(
                max(row["absolute_calibration_gap"] for row in group_bins), 6
            ),
            "populated_bins": len(group_bins),
            "underpowered_bins": sum(
                row["observations"] < minimum_bin_sample for row in group_bins
            ),
            "bin_count": bin_count,
            "minimum_bin_sample": minimum_bin_sample,
            "minimum_group_sample": minimum_group_sample,
            "status": "INSUFFICIENT_SAMPLE" if n < minimum_group_sample else "REVIEW_ONLY",
            "parameter_fitting": False,
        })
    return (
        pd.DataFrame(bin_rows, columns=bin_columns),
        pd.DataFrame(summary_rows, columns=summary_columns),
    )



def combine_market_probability_periods(
    full_game_detail: pd.DataFrame,
    first_half_detail: pd.DataFrame,
) -> pd.DataFrame:
    """Combine calibration observations while explicitly preserving market period.

    The full-game evaluator predates the period column, while the H1 evaluator
    emits it. Assign period at this boundary rather than relying on optional
    upstream columns: H1 observations must never default into full-game groups.
    """
    frames = []
    for detail, period in (
        (full_game_detail, "full_game"),
        (first_half_detail, "h1"),
    ):
        if detail is None or detail.empty:
            continue
        frame = detail.copy()
        frame["period"] = period
        frames.append(frame)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True, sort=False)


def build_period_aware_walk_forward_calibration_evaluation(
    full_game_detail: pd.DataFrame,
    first_half_detail: pd.DataFrame,
    minimum_training_observations: int = 100,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate full-game and H1 histories independently, then combine outputs.

    Running period-specific evaluators separately makes the period boundary
    explicit and prevents an upstream schema/label issue from silently dropping
    an entire market period from the walk-forward report.
    """
    full_detail, full_summary = build_walk_forward_calibration_evaluation(
        combine_market_probability_periods(full_game_detail, None),
        minimum_training_observations=minimum_training_observations,
    )
    h1_detail, h1_summary = build_walk_forward_calibration_evaluation(
        combine_market_probability_periods(None, first_half_detail),
        minimum_training_observations=minimum_training_observations,
    )
    detail = pd.concat([full_detail, h1_detail], ignore_index=True, sort=False)
    summary = pd.concat([full_summary, h1_summary], ignore_index=True, sort=False)
    return detail, summary


def build_walk_forward_calibration_evaluation(
    detail: pd.DataFrame,
    minimum_training_observations: int = 100,
    bootstrap_iterations: int = 2000,
    seed: int = 20261207,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate a calibration overlay using strictly earlier settled dates only.

    For each target date, fit a diagnostic logistic map on prior dates in the
    same model/market group, then score only target-date outcomes. All games on
    a target date share the same pre-date training set. This is an evaluation
    harness, not authorization to use the overlay in production.
    """
    if minimum_training_observations < 1:
        raise ValueError("minimum_training_observations must be positive")
    detail_columns = [
        "period", "model_version", "market", "game_id", "target_date",
        "training_through_date", "training_observations",
        "raw_probability", "calibrated_probability", "outcome",
        "calibration_intercept", "calibration_slope",
    ]
    summary_columns = [
        "period", "model_version", "market", "observations",
        "calibrated_observations", "raw_brier_score", "calibrated_brier_score",
        "brier_improvement", "raw_log_loss", "calibrated_log_loss",
        "log_loss_improvement", "minimum_training_observations", "status",
        "training_fit_performed", "production_map_applied",
        "evaluation_dates", "evaluation_start_date", "evaluation_end_date",
        "brier_improvement_ci95_low", "brier_improvement_ci95_high",
        "log_loss_improvement_ci95_low", "log_loss_improvement_ci95_high",
        "brier_improvement_evidence", "log_loss_improvement_evidence",
        "uncertainty_method",
    ]
    empty_detail = pd.DataFrame(columns=detail_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    required = {
        "model_version", "market", "model_probability", "outcome", "date",
    }
    if detail is None or detail.empty or not required.issubset(detail.columns):
        return empty_detail, empty_summary
    frame = detail.copy()
    if "period" not in frame.columns:
        frame["period"] = "full_game"
    else:
        frame["period"] = frame["period"].fillna("full_game").astype(str).str.strip().str.lower()
        frame.loc[frame["period"].isin(["", "nan", "none", "nat"]), "period"] = "full_game"
    frame["model_probability"] = pd.to_numeric(frame["model_probability"], errors="coerce")
    frame["outcome"] = pd.to_numeric(frame["outcome"], errors="coerce")
    frame["_date"] = pd.to_datetime(frame["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    frame = frame.dropna(subset=[
        "model_version", "market", "model_probability", "outcome", "_date",
    ])
    frame = frame[
        frame["model_probability"].between(0.0, 1.0)
        & frame["outcome"].isin([0.0, 1.0])
    ].copy()
    if frame.empty:
        return empty_detail, empty_summary

    import random
    rng = random.Random(seed)

    def date_block_interval(scored: pd.DataFrame, metric: str):
        """Paired cluster bootstrap, resampling whole target dates rather than games."""
        date_groups = [
            values.astype(float).tolist()
            for _, values in scored.groupby("target_date", sort=True)[metric]
        ]
        if len(date_groups) < 2 or bootstrap_iterations < 1:
            return None, None
        estimates = []
        for _ in range(bootstrap_iterations):
            sampled_dates = [date_groups[rng.randrange(len(date_groups))] for _ in date_groups]
            flattened = [value for day in sampled_dates for value in day]
            estimates.append(sum(flattened) / len(flattened))
        estimates.sort()
        return estimates[int(.025 * (len(estimates) - 1))], estimates[int(.975 * (len(estimates) - 1))]

    def evidence(low, high):
        if low is None or high is None:
            return "INSUFFICIENT_EVALUATION_DATES"
        if low > 0:
            return "CALIBRATED_BETTER"
        if high < 0:
            return "RAW_BETTER"
        return "INCONCLUSIVE"

    output = []
    summaries = []
    for (period, model, market), group in frame.groupby(["period", "model_version", "market"], sort=True):
        group = group.sort_values("_date", kind="stable")
        calibrated_rows = []
        for target_date in sorted(group["_date"].unique()):
            prior = group[group["_date"] < target_date]
            target = group[group["_date"] == target_date]
            if len(prior) < minimum_training_observations:
                continue
            prior_y = prior["outcome"].astype(float)
            if prior_y.nunique() < 2:
                continue
            prior_p = prior["model_probability"].astype(float).clip(1e-15, 1 - 1e-15)
            intercept, slope, fit_status = _diagnostic_calibration_slope_intercept(
                prior_p.tolist(), prior_y.tolist()
            )
            if fit_status != "DIAGNOSTIC_ONLY" or intercept is None or slope is None:
                continue
            for row in target.to_dict("records"):
                raw_probability = min(1 - 1e-15, max(1e-15, float(row["model_probability"])))
                logit = math.log(raw_probability / (1 - raw_probability))
                z = max(-30.0, min(30.0, intercept + slope * logit))
                calibrated_probability = 1.0 / (1.0 + math.exp(-z))
                item = {
                    "period": period,
                    "model_version": str(model),
                    "market": str(market),
                    "game_id": row.get("game_id"),
                    "target_date": target_date,
                    "training_through_date": max(prior["_date"]),
                    "training_observations": int(len(prior)),
                    "raw_probability": raw_probability,
                    "calibrated_probability": calibrated_probability,
                    "outcome": float(row["outcome"]),
                    "calibration_intercept": intercept,
                    "calibration_slope": slope,
                }
                output.append(item)
                calibrated_rows.append(item)

        if calibrated_rows:
            scored = pd.DataFrame(calibrated_rows)
            y = scored["outcome"].astype(float)
            raw = scored["raw_probability"].astype(float).clip(1e-15, 1 - 1e-15)
            cal = scored["calibrated_probability"].astype(float).clip(1e-15, 1 - 1e-15)
            raw_brier = float(((raw - y) ** 2).mean())
            cal_brier = float(((cal - y) ** 2).mean())
            raw_log = float((-(y * raw.map(math.log) + (1-y) * (1-raw).map(math.log))).mean())
            cal_log = float((-(y * cal.map(math.log) + (1-y) * (1-cal).map(math.log))).mean())
            scored["_brier_improvement"] = (raw - y) ** 2 - (cal - y) ** 2
            scored["_log_loss_improvement"] = (
                -(y * raw.map(math.log) + (1-y) * (1-raw).map(math.log))
                + y * cal.map(math.log) + (1-y) * (1-cal).map(math.log)
            )
            b_low, b_high = date_block_interval(scored, "_brier_improvement")
            l_low, l_high = date_block_interval(scored, "_log_loss_improvement")
            evaluation_dates = sorted(scored["target_date"].astype(str).unique())
            summaries.append({
                "period": str(period),
                "model_version": str(model),
                "market": str(market),
                "observations": int(len(group)),
                "calibrated_observations": int(len(scored)),
                "raw_brier_score": round(raw_brier, 6),
                "calibrated_brier_score": round(cal_brier, 6),
                "brier_improvement": round(raw_brier - cal_brier, 6),
                "raw_log_loss": round(raw_log, 6),
                "calibrated_log_loss": round(cal_log, 6),
                "log_loss_improvement": round(raw_log - cal_log, 6),
                "minimum_training_observations": minimum_training_observations,
                "status": "WALK_FORWARD_EVALUATION_ONLY",
                "training_fit_performed": True,
                "production_map_applied": False,
                "evaluation_dates": len(evaluation_dates),
                "evaluation_start_date": evaluation_dates[0],
                "evaluation_end_date": evaluation_dates[-1],
                "brier_improvement_ci95_low": round(b_low, 6) if b_low is not None else None,
                "brier_improvement_ci95_high": round(b_high, 6) if b_high is not None else None,
                "log_loss_improvement_ci95_low": round(l_low, 6) if l_low is not None else None,
                "log_loss_improvement_ci95_high": round(l_high, 6) if l_high is not None else None,
                "brier_improvement_evidence": evidence(b_low, b_high),
                "log_loss_improvement_evidence": evidence(l_low, l_high),
                "uncertainty_method": "PAIRED_TARGET_DATE_BLOCK_BOOTSTRAP",
            })
        else:
            summaries.append({
                "period": str(period),
                "model_version": str(model),
                "market": str(market),
                "observations": int(len(group)),
                "calibrated_observations": 0,
                "minimum_training_observations": minimum_training_observations,
                "status": "INSUFFICIENT_PRIOR_HISTORY",
                "training_fit_performed": False,
                "production_map_applied": False,
                "evaluation_dates": 0,
                "evaluation_start_date": None,
                "evaluation_end_date": None,
                "brier_improvement_ci95_low": None,
                "brier_improvement_ci95_high": None,
                "log_loss_improvement_ci95_low": None,
                "log_loss_improvement_ci95_high": None,
                "brier_improvement_evidence": "INSUFFICIENT_EVALUATION_DATES",
                "log_loss_improvement_evidence": "INSUFFICIENT_EVALUATION_DATES",
                "uncertainty_method": "PAIRED_TARGET_DATE_BLOCK_BOOTSTRAP",
            })
    return (
        pd.DataFrame(output, columns=detail_columns),
        pd.DataFrame(summaries, columns=summary_columns),
    )

def build_moneyline_market_calibration_comparison(
    model_detail: pd.DataFrame,
    market_favorite_detail: pd.DataFrame,
    minimum_sample: int = 100,
    bootstrap_iterations: int = 3000,
    seed: int = 20261207,
) -> pd.DataFrame:
    """Compare model home-win probabilities with same-game no-vig market probabilities.

    Uses exact settled game-ID overlaps and the same home-win outcome for both
    forecasts. The market baseline is derived from paired same-book, strictly
    pre-tip home/away moneyline quotes. This is evaluation-only, not ROI or
    authorization to apply a calibration map.
    """
    columns = [
        "model_version", "paired_games", "evaluation_dates", "date_block_ci_status",
        "model_brier", "market_brier", "model_minus_market_brier",
        "brier_delta_ci95_low", "brier_delta_ci95_high",
        "brier_delta_date_block_ci95_low", "brier_delta_date_block_ci95_high",
        "model_log_loss", "market_log_loss", "model_minus_market_log_loss",
        "log_loss_delta_ci95_low", "log_loss_delta_ci95_high",
        "log_loss_delta_date_block_ci95_low", "log_loss_delta_date_block_ci95_high",
        "model_mean_home_probability", "market_mean_home_probability",
        "observed_home_win_rate", "model_calibration_bias", "market_calibration_bias",
        "status", "uncertainty_method", "benchmark_method",
    ]
    empty = pd.DataFrame(columns=columns)
    if model_detail is None or market_favorite_detail is None or model_detail.empty or market_favorite_detail.empty:
        return empty
    if not {"model_version", "game_id", "market", "model_probability", "outcome"}.issubset(model_detail.columns):
        return empty
    if not {"game_id", "median_home_no_vig_probability", "actual_home_win"}.issubset(market_favorite_detail.columns):
        return empty

    model = model_detail[model_detail["market"].astype(str).str.lower().eq("moneyline")].copy()
    parsed_dates = pd.Series(pd.NaT, index=model.index, dtype="datetime64[ns]")
    for date_column in ("date", "target_date"):
        if date_column in model:
            parsed_dates = parsed_dates.fillna(
                pd.to_datetime(model[date_column], format="mixed", errors="coerce")
            )
    model["_evaluation_date"] = parsed_dates.dt.strftime("%Y-%m-%d")
    model["_game_id"] = model["game_id"].astype("string").str.strip().str.replace(r"\.0+$", "", regex=True)
    model["_model_p"] = pd.to_numeric(model["model_probability"], errors="coerce")
    model["_outcome"] = pd.to_numeric(model["outcome"], errors="coerce")
    model = model.dropna(subset=["_game_id", "_model_p", "_outcome"])
    model = model[
        model["_game_id"].ne("") & model["_model_p"].between(0, 1)
        & model["_outcome"].isin([0, 1])
    ].copy()
    if "side" in model:
        model = model[model["side"].astype(str).str.lower().eq("home")].copy()
    model = model.drop_duplicates(["model_version", "_game_id"], keep="last")

    market = market_favorite_detail.copy()
    market["_game_id"] = market["game_id"].astype("string").str.strip().str.replace(r"\.0+$", "", regex=True)
    market["_market_p"] = pd.to_numeric(market["median_home_no_vig_probability"], errors="coerce")
    market["_outcome"] = pd.to_numeric(market["actual_home_win"], errors="coerce")
    market = market.dropna(subset=["_game_id", "_market_p", "_outcome"])
    market = market[
        market["_game_id"].ne("") & market["_market_p"].between(0, 1)
        & market["_outcome"].isin([0, 1])
    ].copy().drop_duplicates("_game_id", keep="last")
    if model.empty or market.empty:
        return empty

    paired = model.merge(
        market[["_game_id", "_market_p", "_outcome"]],
        on="_game_id", how="inner", suffixes=("_model", "_market"),
        validate="many_to_one",
    )
    paired = paired[paired["_outcome_model"].eq(paired["_outcome_market"])].copy()
    if paired.empty:
        return empty

    import random
    rng = random.Random(seed)
    date_rng = random.Random(seed)
    output = []
    for version, group in paired.groupby("model_version", sort=True):
        y = group["_outcome_model"].astype(float).tolist()
        model_p = [min(1-1e-15, max(1e-15, float(v))) for v in group["_model_p"]]
        market_p = [min(1-1e-15, max(1e-15, float(v))) for v in group["_market_p"]]

        def scores(probabilities):
            brier = [(p-actual)**2 for p, actual in zip(probabilities, y)]
            logloss = [-(actual*math.log(p)+(1-actual)*math.log(1-p)) for p, actual in zip(probabilities, y)]
            return brier, logloss

        model_brier_values, model_log_values = scores(model_p)
        market_brier_values, market_log_values = scores(market_p)
        brier_delta = [a-b for a, b in zip(model_brier_values, market_brier_values)]
        log_delta = [a-b for a, b in zip(model_log_values, market_log_values)]
        n = len(group)

        def interval(values):
            if n < 2 or bootstrap_iterations < 1:
                return None, None
            means = []
            for _ in range(bootstrap_iterations):
                means.append(sum(values[rng.randrange(n)] for _ in range(n))/n)
            means.sort()
            return means[int(.025*(len(means)-1))], means[int(.975*(len(means)-1))]

        def date_block_interval(values, dates):
            if dates.isna().any():
                return None, None
            date_frame = pd.DataFrame({
                "evaluation_date": dates.astype(str).tolist(),
                "delta": values,
            })
            clusters = [
                block.astype(float).tolist()
                for _, block in date_frame.groupby("evaluation_date", sort=True)["delta"]
            ]
            if len(clusters) < 2 or bootstrap_iterations < 1:
                return None, None
            estimates = []
            for _ in range(bootstrap_iterations):
                sampled = [clusters[date_rng.randrange(len(clusters))] for _ in clusters]
                flattened = [value for block in sampled for value in block]
                estimates.append(sum(flattened) / len(flattened))
            estimates.sort()
            return (
                estimates[int(.025*(len(estimates)-1))],
                estimates[int(.975*(len(estimates)-1))],
            )

        evaluation_dates = int(group["_evaluation_date"].nunique())
        if group["_evaluation_date"].isna().any():
            date_block_status = "MISSING_GAME_DATES"
        elif evaluation_dates < 2:
            date_block_status = "INSUFFICIENT_DATES"
        else:
            date_block_status = "AVAILABLE"
        b_date_low, b_date_high = date_block_interval(brier_delta, group["_evaluation_date"])
        l_date_low, l_date_high = date_block_interval(log_delta, group["_evaluation_date"])
        b_low, b_high = interval(brier_delta)
        l_low, l_high = interval(log_delta)
        model_mean, market_mean, observed = sum(model_p)/n, sum(market_p)/n, sum(y)/n
        output.append({
            "model_version": str(version), "paired_games": n,
            "evaluation_dates": evaluation_dates,
            "date_block_ci_status": date_block_status,
            "model_brier": round(sum(model_brier_values)/n, 6),
            "market_brier": round(sum(market_brier_values)/n, 6),
            "model_minus_market_brier": round(sum(brier_delta)/n, 6),
            "brier_delta_ci95_low": round(b_low, 6) if b_low is not None else None,
            "brier_delta_ci95_high": round(b_high, 6) if b_high is not None else None,
            "brier_delta_date_block_ci95_low": round(b_date_low, 6) if b_date_low is not None else None,
            "brier_delta_date_block_ci95_high": round(b_date_high, 6) if b_date_high is not None else None,
            "model_log_loss": round(sum(model_log_values)/n, 6),
            "market_log_loss": round(sum(market_log_values)/n, 6),
            "model_minus_market_log_loss": round(sum(log_delta)/n, 6),
            "log_loss_delta_ci95_low": round(l_low, 6) if l_low is not None else None,
            "log_loss_delta_ci95_high": round(l_high, 6) if l_high is not None else None,
            "log_loss_delta_date_block_ci95_low": round(l_date_low, 6) if l_date_low is not None else None,
            "log_loss_delta_date_block_ci95_high": round(l_date_high, 6) if l_date_high is not None else None,
            "model_mean_home_probability": round(model_mean, 6),
            "market_mean_home_probability": round(market_mean, 6),
            "observed_home_win_rate": round(observed, 6),
            "model_calibration_bias": round(model_mean-observed, 6),
            "market_calibration_bias": round(market_mean-observed, 6),
            "status": "PAIRED_EVALUATION_ONLY" if n >= minimum_sample else "INSUFFICIENT_SAMPLE",
            "uncertainty_method": "PAIRED_GAME_AND_PAIRED_EVALUATION_DATE_BLOCK_BOOTSTRAP",
            "benchmark_method": "same_game_no_vig_median_of_paired_book_pregame_moneylines",
        })
    return pd.DataFrame(output, columns=columns)





def build_walk_forward_moneyline_market_comparison(
    walk_forward_detail: pd.DataFrame,
    market_favorite_detail: pd.DataFrame,
    minimum_sample: int = 100,
    bootstrap_iterations: int = 3000,
    seed: int = 20261207,
) -> pd.DataFrame:
    """Compare strictly walk-forward moneyline probabilities with the no-vig market.

    Only full-game moneyline rows are eligible. Each calibrated probability was
    fitted on strictly earlier settled dates. Model, calibrated, and market
    probabilities are compared on identical game IDs and identical outcomes.
    Confidence intervals resample whole target dates to respect temporal
    clustering; they are not game-level independent bootstrap intervals.
    """
    columns = [
        "model_version", "period", "walk_forward_games", "market_games",
        "paired_oos_games", "oos_games_without_market", "market_games_without_oos_model",
        "oos_market_outcome_mismatch_games", "evaluation_dates",
        "raw_brier", "calibrated_brier", "market_brier",
        "calibrated_minus_raw_brier", "calibrated_minus_raw_brier_ci95_low",
        "calibrated_minus_raw_brier_ci95_high",
        "calibrated_minus_market_brier", "calibrated_minus_market_brier_ci95_low",
        "calibrated_minus_market_brier_ci95_high",
        "raw_log_loss", "calibrated_log_loss", "market_log_loss",
        "calibrated_minus_raw_log_loss", "calibrated_minus_raw_log_loss_ci95_low",
        "calibrated_minus_raw_log_loss_ci95_high",
        "calibrated_minus_market_log_loss", "calibrated_minus_market_log_loss_ci95_low",
        "calibrated_minus_market_log_loss_ci95_high",
        "market_blend_model_weight", "raw_market_blend_brier",
        "calibrated_market_blend_brier", "raw_market_blend_log_loss",
        "calibrated_market_blend_log_loss",
        "raw_blend_minus_market_brier", "raw_blend_minus_market_brier_ci95_low",
        "raw_blend_minus_market_brier_ci95_high",
        "calibrated_blend_minus_market_brier",
        "calibrated_blend_minus_market_brier_ci95_low",
        "calibrated_blend_minus_market_brier_ci95_high",
        "raw_blend_minus_market_log_loss",
        "raw_blend_minus_market_log_loss_ci95_low",
        "raw_blend_minus_market_log_loss_ci95_high",
        "calibrated_blend_minus_market_log_loss",
        "calibrated_blend_minus_market_log_loss_ci95_low",
        "calibrated_blend_minus_market_log_loss_ci95_high",
        "status", "uncertainty_method", "benchmark_method",
    ]
    empty = pd.DataFrame(columns=columns)
    required_walk = {
        "model_version", "game_id", "market", "raw_probability",
        "calibrated_probability", "outcome", "target_date",
    }
    required_market = {
        "game_id", "median_home_no_vig_probability", "actual_home_win",
    }
    if walk_forward_detail is None or market_favorite_detail is None:
        return empty
    if not required_walk.issubset(walk_forward_detail.columns):
        return empty
    if not required_market.issubset(market_favorite_detail.columns):
        return empty

    walk = walk_forward_detail.copy()
    walk["market"] = walk["market"].astype(str).str.lower().str.strip()
    walk = walk[walk["market"].eq("moneyline")].copy()
    if "period" not in walk.columns:
        walk["period"] = "full_game"
    walk["period"] = walk["period"].astype(str).str.lower().str.strip()
    walk = walk[walk["period"].isin(["full_game", "ft"])].copy()
    walk["_game_id"] = (
        walk["game_id"].astype("string").str.strip()
        .str.replace(r"\.0+$", "", regex=True)
    )
    walk["target_date"] = walk["target_date"].astype("string").str.strip()
    for source, target in (
        ("raw_probability", "_raw_p"),
        ("calibrated_probability", "_cal_p"),
        ("outcome", "_outcome"),
    ):
        walk[target] = pd.to_numeric(walk[source], errors="coerce")
    walk = walk.dropna(subset=[
        "model_version", "_game_id", "_raw_p", "_cal_p", "_outcome", "target_date",
    ])
    walk = walk[
        walk["_game_id"].ne("")
        & walk["target_date"].ne("")
        & walk["_raw_p"].between(0, 1)
        & walk["_cal_p"].between(0, 1)
        & walk["_outcome"].isin([0, 1])
    ].copy()
    walk = walk.drop_duplicates(["model_version", "period", "_game_id"], keep="last")

    market = market_favorite_detail.copy()
    market["_game_id"] = (
        market["game_id"].astype("string").str.strip()
        .str.replace(r"\.0+$", "", regex=True)
    )
    market["_market_p"] = pd.to_numeric(
        market["median_home_no_vig_probability"], errors="coerce"
    )
    market["_outcome"] = pd.to_numeric(market["actual_home_win"], errors="coerce")
    market = market.dropna(subset=["_game_id", "_market_p", "_outcome"])
    market = market[
        market["_game_id"].ne("")
        & market["_market_p"].between(0, 1)
        & market["_outcome"].isin([0, 1])
    ].drop_duplicates("_game_id", keep="last")
    if walk.empty:
        return empty

    market_ids = set(market["_game_id"])
    output = []
    import random
    rng = random.Random(seed)

    def score(probabilities, outcomes):
        clipped = [min(1 - 1e-15, max(1e-15, float(p))) for p in probabilities]
        brier = [(p-y)**2 for p, y in zip(clipped, outcomes)]
        logloss = [-(y*math.log(p)+(1-y)*math.log(1-p)) for p, y in zip(clipped, outcomes)]
        return sum(brier)/len(brier), sum(logloss)/len(logloss)

    def date_block_interval(scored, metric):
        clusters = [
            values.astype(float).tolist()
            for _, values in scored.groupby("target_date", sort=True)[metric]
        ]
        if len(clusters) < 2 or bootstrap_iterations < 1:
            return None, None
        estimates = []
        for _ in range(bootstrap_iterations):
            sampled = [clusters[rng.randrange(len(clusters))] for _ in clusters]
            flattened = [value for day in sampled for value in day]
            estimates.append(sum(flattened)/len(flattened))
        estimates.sort()
        return (
            estimates[int(.025*(len(estimates)-1))],
            estimates[int(.975*(len(estimates)-1))],
        )

    for (version, period), group in walk.groupby(["model_version", "period"], sort=True):
        walk_ids = set(group["_game_id"])
        joined = group.merge(
            market[["_game_id", "_market_p", "_outcome"]],
            on="_game_id", how="inner", suffixes=("_walk", "_market"),
            validate="one_to_one",
        )
        mismatches = int((~joined["_outcome_walk"].eq(joined["_outcome_market"])).sum())
        paired = joined[joined["_outcome_walk"].eq(joined["_outcome_market"])].copy()
        n = len(paired)
        evaluation_dates = int(paired["target_date"].nunique()) if n else 0
        if n == 0:
            status = "NO_PAIRED_OOS_MARKET_GAMES"
        elif n < minimum_sample:
            status = "INSUFFICIENT_SAMPLE"
        elif evaluation_dates < 2:
            status = "INSUFFICIENT_EVALUATION_DATES"
        else:
            status = "OOS_PAIRED_EVALUATION_ONLY"
        base = {
            "model_version": str(version),
            "period": str(period),
            "walk_forward_games": len(walk_ids),
            "market_games": len(market_ids),
            "paired_oos_games": n,
            "oos_games_without_market": len(walk_ids-market_ids),
            "market_games_without_oos_model": len(market_ids-walk_ids),
            "oos_market_outcome_mismatch_games": mismatches,
            "evaluation_dates": evaluation_dates,
            "status": status,
            "uncertainty_method": "PAIRED_TARGET_DATE_BLOCK_BOOTSTRAP",
            "benchmark_method": (
                "strictly_prior_date_moneyline_walk_forward_vs_same_game_no_vig_market; "
                "identical_game_ids_and_outcomes"
            ),
        }
        if n == 0:
            output.append(base)
            continue

        outcomes = paired["_outcome_walk"].astype(float).tolist()
        raw_p = paired["_raw_p"].astype(float).tolist()
        cal_p = paired["_cal_p"].astype(float).tolist()
        market_p = paired["_market_p"].astype(float).tolist()
        raw_brier, raw_log = score(raw_p, outcomes)
        cal_brier, cal_log = score(cal_p, outcomes)
        market_brier, market_log = score(market_p, outcomes)

        # A predeclared conservative blend is evaluated as a benchmark only.
        # The 20% model / 80% no-vig market weight is fixed in advance; it is
        # never optimized on the evaluation outcomes and is not used in production.
        model_weight = 0.20
        raw_blend_p = [
            model_weight * model_value + (1.0 - model_weight) * market_value
            for model_value, market_value in zip(raw_p, market_p)
        ]
        cal_blend_p = [
            model_weight * model_value + (1.0 - model_weight) * market_value
            for model_value, market_value in zip(cal_p, market_p)
        ]
        raw_blend_brier, raw_blend_log = score(raw_blend_p, outcomes)
        cal_blend_brier, cal_blend_log = score(cal_blend_p, outcomes)

        def row_scores(probabilities, kind):
            clipped = [min(1-1e-15, max(1e-15, float(p))) for p in probabilities]
            if kind == "brier":
                return [(p-y)**2 for p, y in zip(clipped, outcomes)]
            return [-(y*math.log(p)+(1-y)*math.log(1-p)) for p, y in zip(clipped, outcomes)]

        deltas = {
            "cal_raw_brier": [
                a-b for a,b in zip(row_scores(cal_p, "brier"), row_scores(raw_p, "brier"))
            ],
            "cal_market_brier": [
                a-b for a,b in zip(row_scores(cal_p, "brier"), row_scores(market_p, "brier"))
            ],
            "cal_raw_log": [
                a-b for a,b in zip(row_scores(cal_p, "log"), row_scores(raw_p, "log"))
            ],
            "cal_market_log": [
                a-b for a,b in zip(row_scores(cal_p, "log"), row_scores(market_p, "log"))
            ],
            "raw_blend_market_brier": [
                a-b for a,b in zip(row_scores(raw_blend_p, "brier"), row_scores(market_p, "brier"))
            ],
            "cal_blend_market_brier": [
                a-b for a,b in zip(row_scores(cal_blend_p, "brier"), row_scores(market_p, "brier"))
            ],
            "raw_blend_market_log": [
                a-b for a,b in zip(row_scores(raw_blend_p, "log"), row_scores(market_p, "log"))
            ],
            "cal_blend_market_log": [
                a-b for a,b in zip(row_scores(cal_blend_p, "log"), row_scores(market_p, "log"))
            ],
        }
        intervals = {name: date_block_interval(paired.assign(**{name: values}), name)
                     for name, values in deltas.items()}
        base.update({
            "raw_brier": round(raw_brier, 6),
            "calibrated_brier": round(cal_brier, 6),
            "market_brier": round(market_brier, 6),
            "calibrated_minus_raw_brier": round(sum(deltas["cal_raw_brier"])/n, 6),
            "calibrated_minus_raw_brier_ci95_low": round(intervals["cal_raw_brier"][0], 6) if intervals["cal_raw_brier"][0] is not None else None,
            "calibrated_minus_raw_brier_ci95_high": round(intervals["cal_raw_brier"][1], 6) if intervals["cal_raw_brier"][1] is not None else None,
            "calibrated_minus_market_brier": round(sum(deltas["cal_market_brier"])/n, 6),
            "calibrated_minus_market_brier_ci95_low": round(intervals["cal_market_brier"][0], 6) if intervals["cal_market_brier"][0] is not None else None,
            "calibrated_minus_market_brier_ci95_high": round(intervals["cal_market_brier"][1], 6) if intervals["cal_market_brier"][1] is not None else None,
            "raw_log_loss": round(raw_log, 6),
            "calibrated_log_loss": round(cal_log, 6),
            "market_log_loss": round(market_log, 6),
            "calibrated_minus_raw_log_loss": round(sum(deltas["cal_raw_log"])/n, 6),
            "calibrated_minus_raw_log_loss_ci95_low": round(intervals["cal_raw_log"][0], 6) if intervals["cal_raw_log"][0] is not None else None,
            "calibrated_minus_raw_log_loss_ci95_high": round(intervals["cal_raw_log"][1], 6) if intervals["cal_raw_log"][1] is not None else None,
            "calibrated_minus_market_log_loss": round(sum(deltas["cal_market_log"])/n, 6),
            "calibrated_minus_market_log_loss_ci95_low": round(intervals["cal_market_log"][0], 6) if intervals["cal_market_log"][0] is not None else None,
            "calibrated_minus_market_log_loss_ci95_high": round(intervals["cal_market_log"][1], 6) if intervals["cal_market_log"][1] is not None else None,
            "market_blend_model_weight": model_weight,
            "raw_market_blend_brier": round(raw_blend_brier, 6),
            "calibrated_market_blend_brier": round(cal_blend_brier, 6),
            "raw_market_blend_log_loss": round(raw_blend_log, 6),
            "calibrated_market_blend_log_loss": round(cal_blend_log, 6),
            "raw_blend_minus_market_brier": round(sum(deltas["raw_blend_market_brier"])/n, 6),
            "raw_blend_minus_market_brier_ci95_low": round(intervals["raw_blend_market_brier"][0], 6) if intervals["raw_blend_market_brier"][0] is not None else None,
            "raw_blend_minus_market_brier_ci95_high": round(intervals["raw_blend_market_brier"][1], 6) if intervals["raw_blend_market_brier"][1] is not None else None,
            "calibrated_blend_minus_market_brier": round(sum(deltas["cal_blend_market_brier"])/n, 6),
            "calibrated_blend_minus_market_brier_ci95_low": round(intervals["cal_blend_market_brier"][0], 6) if intervals["cal_blend_market_brier"][0] is not None else None,
            "calibrated_blend_minus_market_brier_ci95_high": round(intervals["cal_blend_market_brier"][1], 6) if intervals["cal_blend_market_brier"][1] is not None else None,
            "raw_blend_minus_market_log_loss": round(sum(deltas["raw_blend_market_log"])/n, 6),
            "raw_blend_minus_market_log_loss_ci95_low": round(intervals["raw_blend_market_log"][0], 6) if intervals["raw_blend_market_log"][0] is not None else None,
            "raw_blend_minus_market_log_loss_ci95_high": round(intervals["raw_blend_market_log"][1], 6) if intervals["raw_blend_market_log"][1] is not None else None,
            "calibrated_blend_minus_market_log_loss": round(sum(deltas["cal_blend_market_log"])/n, 6),
            "calibrated_blend_minus_market_log_loss_ci95_low": round(intervals["cal_blend_market_log"][0], 6) if intervals["cal_blend_market_log"][0] is not None else None,
            "calibrated_blend_minus_market_log_loss_ci95_high": round(intervals["cal_blend_market_log"][1], 6) if intervals["cal_blend_market_log"][1] is not None else None,
        })
        output.append(base)
    return pd.DataFrame(output, columns=columns)



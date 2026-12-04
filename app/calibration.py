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

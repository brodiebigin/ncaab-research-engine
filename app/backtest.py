"""Persistent out-of-sample model evaluation; no parameter fitting occurs here."""
from pathlib import Path
import math
import re
import tempfile
import pandas as pd
from models.projection import _norm_team

V2_FIELDS = (
    "v2_projected_home",
    "v2_projected_away",
    "v2_projected_margin_home",
    "v2_projected_total",
    "v2_projected_pace",
    "v2_home_four_factor_adjustment_per100",
    "v2_away_four_factor_adjustment_per100",
    "v2_four_factor_status",
    "v2_four_factor_source",
    "v2_home_factor_games",
    "v2_away_factor_games",
    "v2_model",
)


def _game_key(value):
    if pd.isna(value):
        return ""
    text = str(value).strip()
    try:
        number = float(text)
        if number.is_integer():
            return str(int(number))
    except (TypeError, ValueError):
        pass
    return text


def _v2_version_slug(value) -> str:
    label = str(value or "UNVERSIONED").strip()
    return re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "unknown"


def update_projection_history(path: Path, projections: list[dict]) -> pd.DataFrame:
    """Keep first V1 baseline and first V2 snapshot for every model version.

    Legacy v2_* columns remain a backward-compatible first-V2 snapshot. Additional
    versions receive namespaced columns, preventing a new V2 release from overwriting
    or being pooled into the prior V2 model's historical predictions.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame(projections)
    if path.exists():
        old = pd.read_csv(path)
        combined = pd.concat([old, new], ignore_index=True, sort=False)
    else:
        combined = new
    if combined.empty:
        return combined
    if "game_id" not in combined:
        raise ValueError("Projection history requires game_id")

    combined["game_id"] = combined["game_id"].map(_game_key)
    combined = combined[combined["game_id"] != ""].copy()
    if "projected_at_utc" not in combined:
        combined["projected_at_utc"] = pd.NA
    combined["_projection_time"] = pd.to_datetime(
        combined["projected_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    combined = combined.sort_values(
        ["_projection_time"], na_position="last", kind="stable"
    )

    rows = []
    v2_required = {"v2_projected_margin_home", "v2_projected_total"}
    for game_id, group in combined.groupby("game_id", sort=False):
        baseline_candidates = group.dropna(
            subset=["projected_margin_home", "projected_total"]
        )
        if baseline_candidates.empty:
            base = group.iloc[0].drop(labels=["_projection_time"]).to_dict()
        else:
            base = baseline_candidates.iloc[0].drop(labels=["_projection_time"]).to_dict()

        if v2_required.issubset(group.columns):
            v2_candidates = group.dropna(subset=list(v2_required)).copy()
        else:
            v2_candidates = pd.DataFrame()

        if not v2_candidates.empty:
            if "v2_projected_at_utc" in v2_candidates:
                v2_candidates["_v2_time"] = v2_candidates["v2_projected_at_utc"].where(
                    v2_candidates["v2_projected_at_utc"].notna(),
                    v2_candidates["projected_at_utc"],
                )
            else:
                v2_candidates["_v2_time"] = v2_candidates["projected_at_utc"]
            v2_candidates["_v2_time"] = pd.to_datetime(
                v2_candidates["_v2_time"], format="mixed", utc=True, errors="coerce"
            )
            if "v2_model" in v2_candidates:
                v2_candidates["_v2_version"] = v2_candidates["v2_model"].fillna(
                    "UNVERSIONED"
                ).astype(str)
            else:
                v2_candidates["_v2_version"] = "UNVERSIONED"

            for version, version_group in v2_candidates.groupby(
                "_v2_version", sort=False
            ):
                snapshot = version_group.sort_values(
                    "_v2_time", na_position="last", kind="stable"
                ).iloc[0]
                slug = _v2_version_slug(version)
                prefix = f"v2model_{slug}_"
                for field in V2_FIELDS:
                    if field in snapshot.index and pd.notna(snapshot[field]):
                        suffix = field[3:] if field.startswith("v2_") else field
                        base[f"{prefix}{suffix}"] = snapshot[field]
                base[f"{prefix}projected_at_utc"] = (
                    snapshot.get("v2_projected_at_utc")
                    if pd.notna(snapshot.get("v2_projected_at_utc"))
                    else snapshot.get("projected_at_utc")
                )

            # Preserve original v2_* columns as the first observed V2 version.
            first = v2_candidates.sort_values(
                "_v2_time", na_position="last", kind="stable"
            ).iloc[0]
            for field in V2_FIELDS:
                if field in first.index and pd.notna(first[field]):
                    base[field] = first[field]
            base["v2_projected_at_utc"] = (
                first.get("v2_projected_at_utc")
                if pd.notna(first.get("v2_projected_at_utc"))
                else first.get("projected_at_utc")
            )
        elif "v2_projected_at_utc" not in base:
            base["v2_projected_at_utc"] = pd.NA

        base["game_id"] = game_id
        rows.append(base)

    result = pd.DataFrame(rows)
    result.to_csv(path, index=False)
    return result


def _paired_bootstrap_mean_ci(values, confidence=0.95, iterations=5000, seed=20261204):
    """Deterministic percentile-bootstrap CI for a paired per-game error delta.

    Positive values mean V2 has larger absolute error than V1. This is a
    descriptive uncertainty interval, not a promotion test or a substitute
    for a sufficiently large chronological out-of-sample sample.
    """
    import random

    sample = [float(value) for value in values if pd.notna(value)]
    n = len(sample)
    if not n:
        return {"games": 0, "mean": None, "ci_low": None, "ci_high": None}
    mean = sum(sample) / n
    if n == 1:
        return {"games": 1, "mean": round(mean, 6), "ci_low": None, "ci_high": None}
    rng = random.Random(seed)
    estimates = []
    for _ in range(max(100, int(iterations))):
        estimates.append(sum(rng.choice(sample) for _ in range(n)) / n)
    estimates.sort()
    alpha = (1.0 - confidence) / 2.0
    low_index = max(0, min(len(estimates) - 1, int(math.floor(alpha * len(estimates)))))
    high_index = max(0, min(len(estimates) - 1, int(math.ceil((1.0 - alpha) * len(estimates))) - 1))
    return {
        "games": n,
        "mean": round(mean, 6),
        "ci_low": round(estimates[low_index], 6),
        "ci_high": round(estimates[high_index], 6),
    }


def _directional_accuracy(predicted, actual):
    """Score predicted game-winner direction; ties and missing values are excluded."""
    frame = pd.DataFrame({
        "predicted": pd.to_numeric(predicted, errors="coerce"),
        "actual": pd.to_numeric(actual, errors="coerce"),
    }).dropna()
    frame = frame[(frame["predicted"] != 0) & (frame["actual"] != 0)]
    if frame.empty:
        return {"correct": 0, "incorrect": 0, "games": 0, "accuracy_pct": None}
    correct = int(((frame["predicted"] > 0) == (frame["actual"] > 0)).sum())
    games = int(len(frame))
    return {
        "correct": correct,
        "incorrect": games - correct,
        "games": games,
        "accuracy_pct": round(100.0 * correct / games, 2),
    }


def _pregame_tip_utc(date_value, tip_value):
    """Parse a listed Eastern tip time into an aware UTC timestamp."""
    if pd.isna(date_value) or pd.isna(tip_value):
        return pd.NaT
    clock = re.sub(r"\s+(ET|EST|EDT)$", "", str(tip_value).strip(), flags=re.I)
    local = pd.to_datetime(f"{str(date_value).strip()} {clock}", errors="coerce")
    if pd.isna(local):
        return pd.NaT
    try:
        return local.tz_localize(
            "America/New_York", ambiguous="NaT", nonexistent="NaT"
        ).tz_convert("UTC")
    except (TypeError, ValueError):
        return pd.NaT


def _enforce_pregame_only(joined: pd.DataFrame):
    """Exclude post-tip V1 rows and independently invalidate post-tip V2 versions."""
    result = joined.copy()
    before = len(result)
    has_tip = (
        ("date_result" in result or "date_pred" in result or "date" in result)
        and ("tip_time_result" in result or "tip_time_pred" in result or "tip_time" in result)
    )
    if "pregame_eligible" in result:
        flag = result["pregame_eligible"].astype(str).str.strip().str.lower()
        result = result[~flag.isin({"false", "0", "no", "n"})].copy()

    excluded_v1 = 0
    if has_tip:
        date_col = next(c for c in ("date_result", "date_pred", "date") if c in result)
        tip_col = next(c for c in ("tip_time_result", "tip_time_pred", "tip_time") if c in result)
        tips = pd.Series(
            [_pregame_tip_utc(d, t) for d, t in zip(result[date_col], result[tip_col])],
            index=result.index, dtype="datetime64[ns, UTC]",
        )
        projected = pd.to_datetime(
            result.get("projected_at_utc", pd.Series(pd.NaT, index=result.index)),
            format="mixed", utc=True, errors="coerce",
        )
        valid = tips.notna() & projected.notna() & projected.lt(tips)
        excluded_v1 = int((~valid).sum())
        result = result.loc[valid].copy()
        tips = tips.loc[valid]

        # V2 is audited separately: a valid V1 timestamp must not legitimize
        # a V2 snapshot captured at or after tip.
        v2_pairs = []
        if {"v2_projected_margin_home", "v2_projected_total"}.issubset(result.columns):
            v2_pairs.append(("v2_projected_at_utc", "v2_projected_margin_home", "v2_projected_total"))
        for margin_col in [
            c for c in result.columns
            if c.startswith("v2model_") and c.endswith("_projected_margin_home")
        ]:
            prefix = margin_col[:-len("projected_margin_home")]
            total_col, time_col = prefix + "projected_total", prefix + "projected_at_utc"
            if total_col in result:
                v2_pairs.append((time_col, margin_col, total_col))
        for time_col, margin_col, total_col in v2_pairs:
            if time_col not in result:
                result.loc[:, [margin_col, total_col]] = float("nan")
                continue
            v2_time = pd.to_datetime(result[time_col], format="mixed", utc=True, errors="coerce")
            valid_v2 = v2_time.notna() & v2_time.lt(tips)
            result.loc[~valid_v2, [margin_col, total_col]] = float("nan")

    return result, {
        "pregame_filter_applied": bool(has_tip or "pregame_eligible" in joined),
        "pregame_rows_excluded": int(before - len(result)),
        "post_tip_v1_rows_excluded": excluded_v1,
    }



def build_selective_winner_accuracy_diagnostics(rows: pd.DataFrame) -> pd.DataFrame:
    """Measure winner accuracy at increasingly selective margin-confidence cutoffs.

    This is a descriptive diagnostic, not a probability calibration or betting
    edge test. Each model version is evaluated separately on the same eligible
    settled rows. V3 HCA-neutral is reported explicitly but flagged as identical
    to V1 for winner direction because its margin projection is unchanged.
    """
    columns = [
        "model_version", "diagnostic_type", "confidence_band",
        "minimum_absolute_projected_margin", "band_upper_margin_exclusive", "games",
        "coverage_pct", "winner_correct", "winner_incorrect",
        "winner_accuracy_pct", "winner_accuracy_ci95_low_pct",
        "winner_accuracy_ci95_high_pct", "winner_projection_equivalent_to_v1",
        "status", "target_accuracy_pct", "target_reached",
    ]
    if rows is None or rows.empty or not {
        "actual_margin_home", "projected_margin_home"
    }.issubset(rows.columns):
        return pd.DataFrame(columns=columns)

    models = [("original_baseline_v1", "projected_margin_home", None, False)]
    if "v2_projected_margin_home" in rows.columns:
        if "v2_model" in rows.columns:
            labels = rows["v2_model"].fillna("UNVERSIONED").astype(str)
            for version in sorted(labels.unique()):
                slug_mask = labels.eq(version)
                models.append((version, "v2_projected_margin_home", slug_mask, False))
        else:
            models.append(("experimental_interaction_v2", "v2_projected_margin_home", None, False))

    if "v3_projected_margin_home" in rows.columns:
        models.append(("experimental_v3_hca_neutral", "v3_projected_margin_home", None, True))

    thresholds = (0.0, 3.0, 5.0, 7.0, 10.0, 12.0, 15.0, 18.0)
    output = []
    for model in models:
        version, margin_col, version_mask, equivalent_to_v1 = model
        subset = rows.copy()
        if version_mask is not None:
            subset = subset.loc[version_mask].copy()
        if margin_col not in subset:
            continue
        subset["_predicted_margin"] = pd.to_numeric(subset[margin_col], errors="coerce")
        subset["_actual_margin"] = pd.to_numeric(subset["actual_margin_home"], errors="coerce")
        subset = subset.dropna(subset=["_predicted_margin", "_actual_margin"])
        subset = subset[(subset["_predicted_margin"] != 0) & (subset["_actual_margin"] != 0)]
        if subset.empty:
            continue
        coverage_base = len(subset)
        diagnostics = [
            ("cumulative_threshold", f"{threshold:g}+", subset[subset["_predicted_margin"].abs() >= threshold], threshold, None)
            for threshold in thresholds
        ]
        bands = ((0.0, 3.0), (3.0, 5.0), (5.0, 7.0), (7.0, 10.0),
                 (10.0, 15.0), (15.0, float("inf")))
        for lower, upper in bands:
            selected = subset[(subset["_predicted_margin"].abs() >= lower)
                              & (subset["_predicted_margin"].abs() < upper)]
            label = f"{lower:g}-{upper:g}" if math.isfinite(upper) else f"{lower:g}+"
            diagnostics.append(("margin_band", label, selected, lower, upper))
        for diagnostic_type, band, selected, threshold, upper in diagnostics:
            n = len(selected)
            correct = int(((selected["_predicted_margin"] > 0) == (selected["_actual_margin"] > 0)).sum())
            accuracy = 100.0 * correct / n if n else None
            # Wilson score interval prevents a noisy point estimate from being
            # treated as proof that the 80% target has been achieved.
            if n:
                z = 1.96
                p_hat = correct / n
                denominator = 1.0 + z * z / n
                center = (p_hat + z * z / (2.0 * n)) / denominator
                radius = (
                    z * math.sqrt(
                        p_hat * (1.0 - p_hat) / n
                        + z * z / (4.0 * n * n)
                    ) / denominator
                )
                accuracy_ci_low = 100.0 * (center - radius)
                accuracy_ci_high = 100.0 * (center + radius)
            else:
                accuracy_ci_low = accuracy_ci_high = None
            output.append({
                "model_version": version,
                "diagnostic_type": diagnostic_type,
                "confidence_band": band,
                "minimum_absolute_projected_margin": threshold,
                "games": n,
                "coverage_pct": round(100.0 * n / coverage_base, 2),
                "band_upper_margin_exclusive": upper,
                "winner_correct": correct,
                "winner_incorrect": n - correct,
                "winner_accuracy_pct": round(accuracy, 2) if accuracy is not None else None,
                "winner_accuracy_ci95_low_pct": round(accuracy_ci_low, 2) if accuracy_ci_low is not None else None,
                "winner_accuracy_ci95_high_pct": round(accuracy_ci_high, 2) if accuracy_ci_high is not None else None,
                "winner_projection_equivalent_to_v1": equivalent_to_v1,
                "status": "REVIEW_ONLY" if n >= 100 else "INSUFFICIENT_SAMPLE",
                "target_accuracy_pct": 80.0,
                "target_reached": bool(
                    accuracy_ci_low is not None and accuracy_ci_low >= 80.0 and n >= 100
                ),
            })
    return pd.DataFrame(output, columns=columns)


def evaluate_backtest(schedule_path: Path, projection_path: Path):
    empty = pd.DataFrame()
    if not schedule_path.exists() or not projection_path.exists():
        return empty, {"status": "NO_DATA", "games": 0}
    scores = pd.read_csv(schedule_path)
    preds = pd.read_csv(projection_path)
    if scores.empty or preds.empty or "game_id" not in scores or "game_id" not in preds:
        return empty, {"status": "NO_DATA", "games": 0}

    preds["game_id"] = preds["game_id"].map(_game_key)
    scores["game_id"] = scores["game_id"].map(_game_key)
    # Only verified finals are eligible; never let a stale pre/live row replace a final.
    if "status" in scores:
        scores = scores[scores["status"].astype(str).str.lower().str.contains("final", na=False)]
    scores = scores.drop_duplicates("game_id", keep="last")
    joined = preds.merge(scores, on="game_id", how="inner", suffixes=("_pred", "_result"))
    joined, pregame_audit = _enforce_pregame_only(joined)
    joined["home_score"] = pd.to_numeric(joined.get("home_score"), errors="coerce")
    joined["away_score"] = pd.to_numeric(joined.get("away_score"), errors="coerce")
    joined = joined.dropna(
        subset=["home_score", "away_score", "projected_margin_home", "projected_total"]
    )
    # A provider can label an unplayed/postponed game FINAL while leaving a 0-0
    # placeholder. Zero-point finals are not valid NCAA basketball results.
    joined = joined[(joined["home_score"] > 0) & (joined["away_score"] > 0)].copy()
    if "status" in joined:
        joined = joined[joined["status"].astype(str).str.lower().str.contains("final", na=False)]
    if joined.empty:
        return empty, {"status": "NO_PREGAME_PROJECTIONS" if pregame_audit["pregame_filter_applied"] else "NO_SETTLED_GAMES",
                       "games": 0, **pregame_audit}

    joined["actual_margin_home"] = joined["home_score"] - joined["away_score"]
    joined["actual_total"] = joined["home_score"] + joined["away_score"]
    joined["margin_error_home"] = pd.to_numeric(joined["projected_margin_home"]) - joined["actual_margin_home"]
    joined["total_error"] = pd.to_numeric(joined["projected_total"]) - joined["actual_total"]
    joined["abs_margin_error"] = joined["margin_error_home"].abs()
    joined["abs_total_error"] = joined["total_error"].abs()
    joined["squared_margin_error"] = joined["margin_error_home"] ** 2
    joined["squared_total_error"] = joined["total_error"] ** 2
    n = len(joined)
    summary = {
        "status": "INSUFFICIENT_SAMPLE" if n < 100 else "EVALUATION_ONLY",
        "games": n,
        "baseline_v1_margin_mae": round(float(joined["abs_margin_error"].mean()), 3),
        "baseline_v1_margin_rmse": round(float(joined["squared_margin_error"].mean() ** 0.5), 3),
        "baseline_v1_margin_bias": round(float(joined["margin_error_home"].mean()), 3),
        "baseline_v1_total_mae": round(float(joined["abs_total_error"].mean()), 3),
        "baseline_v1_total_rmse": round(float(joined["squared_total_error"].mean() ** 0.5), 3),
        "baseline_v1_total_bias": round(float(joined["total_error"].mean()), 3),
        "parameter_fitting": False,
        **pregame_audit,
    }

    v1_direction = _directional_accuracy(
        joined["projected_margin_home"], joined["actual_margin_home"]
    )
    summary.update({
        "baseline_v1_winner_correct": v1_direction["correct"],
        "baseline_v1_winner_incorrect": v1_direction["incorrect"],
        "baseline_v1_winner_games": v1_direction["games"],
        "baseline_v1_winner_accuracy_pct": v1_direction["accuracy_pct"],
    })

    required_v2 = {"v2_projected_margin_home", "v2_projected_total"}
    if required_v2.issubset(joined.columns):
        v2_rows = joined.dropna(subset=list(required_v2)).copy()
        if not v2_rows.empty:
            v2_rows["v2_margin_error_home"] = (
                pd.to_numeric(v2_rows["v2_projected_margin_home"]) - v2_rows["actual_margin_home"]
            )
            v2_rows["v2_total_error"] = (
                pd.to_numeric(v2_rows["v2_projected_total"]) - v2_rows["actual_total"]
            )
            v2_margin_mae = float(v2_rows["v2_margin_error_home"].abs().mean())
            v2_total_mae = float(v2_rows["v2_total_error"].abs().mean())
            v2_direction = _directional_accuracy(
                v2_rows["v2_projected_margin_home"], v2_rows["actual_margin_home"]
            )
            # Keep metrics separated by V2 implementation. A new model version
            # must never inherit the old version's historical record.
            version_metrics = {}
            if "v2_model" in v2_rows.columns:
                version_labels = v2_rows["v2_model"].fillna("UNVERSIONED").astype(str)
            else:
                version_labels = pd.Series("UNVERSIONED", index=v2_rows.index)
            for version in sorted(version_labels.unique()):
                group = v2_rows.loc[version_labels == version]
                slug = re.sub(r"[^a-z0-9]+", "_", version.lower()).strip("_") or "unknown"
                margin_errors = pd.to_numeric(group["v2_margin_error_home"], errors="coerce").dropna()
                total_errors = pd.to_numeric(group["v2_total_error"], errors="coerce").dropna()
                direction = _directional_accuracy(
                    group["v2_projected_margin_home"], group["actual_margin_home"]
                )
                version_metrics[version] = {
                    "games": int(len(group)),
                    "winner_correct": direction["correct"],
                    "winner_incorrect": direction["incorrect"],
                    "winner_accuracy_pct": direction["accuracy_pct"],
                    "margin_mae": round(float(margin_errors.abs().mean()), 3) if not margin_errors.empty else None,
                    "total_mae": round(float(total_errors.abs().mean()), 3) if not total_errors.empty else None,
                }
                summary[f"v2_version_{slug}_games"] = int(len(group))
                summary[f"v2_version_{slug}_winner_accuracy_pct"] = direction["accuracy_pct"]
                summary[f"v2_version_{slug}_margin_mae"] = version_metrics[version]["margin_mae"]
                summary[f"v2_version_{slug}_total_mae"] = version_metrics[version]["total_mae"]
            summary["experimental_v2_model_versions"] = ";".join(sorted(version_metrics))
            summary["experimental_v2_version_metrics"] = str(version_metrics)

            margin_delta_ci = _paired_bootstrap_mean_ci(
                v2_rows["v2_margin_error_home"].abs() - v2_rows["margin_error_home"].abs()
            )
            total_delta_ci = _paired_bootstrap_mean_ci(
                v2_rows["v2_total_error"].abs() - v2_rows["total_error"].abs(),
                seed=20261205,
            )
            summary.update({
                "v2_vs_v1_margin_mae_delta_ci_games": margin_delta_ci["games"],
                "v2_vs_v1_margin_mae_delta_ci95_low": margin_delta_ci["ci_low"],
                "v2_vs_v1_margin_mae_delta_ci95_high": margin_delta_ci["ci_high"],
                "v2_vs_v1_total_mae_delta_ci_games": total_delta_ci["games"],
                "v2_vs_v1_total_mae_delta_ci95_low": total_delta_ci["ci_low"],
                "v2_vs_v1_total_mae_delta_ci95_high": total_delta_ci["ci_high"],
                "v2_vs_v1_uncertainty_method": "paired_game_bootstrap_percentile_95pct",
                "experimental_v2_winner_correct": v2_direction["correct"],
                "experimental_v2_winner_incorrect": v2_direction["incorrect"],
                "experimental_v2_winner_games": v2_direction["games"],
                "experimental_v2_winner_accuracy_pct": v2_direction["accuracy_pct"],
                "experimental_v2_games": len(v2_rows),
                "experimental_v2_margin_mae": round(v2_margin_mae, 3),
                "experimental_v2_margin_rmse": round(float((v2_rows["v2_margin_error_home"] ** 2).mean() ** 0.5), 3),
                "experimental_v2_margin_bias": round(float(v2_rows["v2_margin_error_home"].mean()), 3),
                "experimental_v2_total_mae": round(v2_total_mae, 3),
                "experimental_v2_total_rmse": round(float((v2_rows["v2_total_error"] ** 2).mean() ** 0.5), 3),
                "experimental_v2_total_bias": round(float(v2_rows["v2_total_error"].mean()), 3),
                "v2_vs_v1_margin_mae_delta": round(v2_margin_mae - float(v2_rows["margin_error_home"].abs().mean()), 3),
                "v2_vs_v1_total_mae_delta": round(v2_total_mae - float(v2_rows["total_error"].abs().mean()), 3),
                "v2_comparison_is_paired": True,
            })
            joined = joined.merge(
                v2_rows[["game_id", "v2_margin_error_home", "v2_total_error"]],
                on="game_id", how="left",
            )
    # Evaluate every persisted V2 implementation separately. This prevents
    # projections from a retired formula being counted as evidence for a newer one.
    version_margin_columns = [
        column for column in joined.columns
        if column.startswith("v2model_") and column.endswith("_projected_margin_home")
    ]
    latest_v2_versions = []
    for margin_column in version_margin_columns:
        prefix = margin_column[:-len("projected_margin_home")]
        total_column = prefix + "projected_total"
        model_column = prefix + "model"
        if total_column not in joined.columns:
            continue
        version_rows = joined.dropna(subset=[margin_column, total_column]).copy()
        if version_rows.empty:
            continue
        version_rows["_version_margin_error"] = (
            pd.to_numeric(version_rows[margin_column], errors="coerce")
            - version_rows["actual_margin_home"]
        )
        version_rows["_version_total_error"] = (
            pd.to_numeric(version_rows[total_column], errors="coerce")
            - version_rows["actual_total"]
        )
        version_rows = version_rows.dropna(
            subset=["_version_margin_error", "_version_total_error"]
        )
        if version_rows.empty:
            continue
        version_label = (
            str(version_rows[model_column].dropna().iloc[0])
            if model_column in version_rows and version_rows[model_column].notna().any()
            else prefix.removeprefix("v2model_").rstrip("_")
        )
        slug = _v2_version_slug(version_label)
        time_column = prefix + "projected_at_utc"
        version_time = (
            pd.to_datetime(version_rows[time_column], format="mixed", utc=True, errors="coerce").max()
            if time_column in version_rows else pd.NaT
        )
        latest_v2_versions.append((version_time, version_label, len(version_rows)))
        direction = _directional_accuracy(
            version_rows[margin_column], version_rows["actual_margin_home"]
        )
        paired_v1_direction = _directional_accuracy(
            version_rows["projected_margin_home"], version_rows["actual_margin_home"]
        )
        v1_margin_mae = float(pd.to_numeric(version_rows["margin_error_home"]).abs().mean())
        v1_total_mae = float(pd.to_numeric(version_rows["total_error"]).abs().mean())
        summary.update({
            f"v2_version_{slug}_games": int(len(version_rows)),
            f"v2_version_{slug}_winner_correct": direction["correct"],
            f"v2_version_{slug}_winner_incorrect": direction["incorrect"],
            f"v2_version_{slug}_winner_accuracy_pct": direction["accuracy_pct"],
            f"v2_version_{slug}_margin_mae": round(
                float(version_rows["_version_margin_error"].abs().mean()), 3
            ),
            f"v2_version_{slug}_total_mae": round(
                float(version_rows["_version_total_error"].abs().mean()), 3
            ),
            f"v2_version_{slug}_margin_mae_delta_vs_v1": round(
                float(version_rows["_version_margin_error"].abs().mean()) - v1_margin_mae, 3
            ),
            f"v2_version_{slug}_total_mae_delta_vs_v1": round(
                float(version_rows["_version_total_error"].abs().mean()) - v1_total_mae, 3
            ),
            f"v2_version_{slug}_winner_accuracy_delta_vs_v1_pp": (
                round(direction["accuracy_pct"] - paired_v1_direction["accuracy_pct"], 2)
                if direction["accuracy_pct"] is not None and paired_v1_direction["accuracy_pct"] is not None
                else None
            ),
        })
        joined = joined.merge(
            version_rows[["game_id", "_version_margin_error", "_version_total_error"]].rename(
                columns={
                    "_version_margin_error": f"{prefix}margin_error_home",
                    "_version_total_error": f"{prefix}total_error",
                }
            ),
            on="game_id", how="left",
        )
    if latest_v2_versions:
        latest_v2_versions.sort(
            key=lambda item: item[0] if pd.notna(item[0]) else pd.Timestamp.min.tz_localize("UTC")
        )
        _, latest_label, latest_games = latest_v2_versions[-1]
        summary["experimental_v2_latest_version"] = latest_label
        summary["experimental_v2_latest_version_games"] = latest_games
    elif "v2_model" in joined and joined["v2_model"].notna().any():
        summary["experimental_v2_latest_version"] = str(joined["v2_model"].dropna().iloc[0])
        summary["experimental_v2_latest_version_games"] = int(
            joined.dropna(subset=["v2_projected_margin_home", "v2_projected_total"]).shape[0]
        )
    elif "experimental_v2_games" in summary:
        summary["experimental_v2_latest_version"] = "legacy_unversioned_v2"
        summary["experimental_v2_latest_version_games"] = summary["experimental_v2_games"]
    return joined, summary

def _tip_time_bucket(value) -> str:
    """Classify the explicitly listed clock time without substring heuristics."""
    text = str(value or "").strip().upper()
    match = re.search(r"(?<!\d)(\d{1,2}):([0-5]\d)\s*([AP]M)?", text)
    if not match:
        return "UNKNOWN"
    hour = int(match.group(1))
    meridiem = match.group(3)
    if meridiem:
        if not 1 <= hour <= 12:
            return "UNKNOWN"
        hour = hour % 12 + (12 if meridiem == "PM" else 0)
    elif not 0 <= hour <= 23:
        return "UNKNOWN"
    if 5 <= hour < 12:
        return "MORNING"
    if 12 <= hour < 17:
        return "AFTERNOON"
    if 17 <= hour <= 23:
        return "EVENING"
    return "OVERNIGHT"



def evaluate_v3_hca_neutral_experiment(backtest_rows: pd.DataFrame) -> dict:
    """Paired diagnostic for V1 totals with the full HCA contribution removed.

    V3 keeps the V1 projected margin unchanged and subtracts the V1 home-court
    addition from non-neutral projected totals. It is an isolated experiment,
    not a fitted model or an authorization to use raw EV.
    """
    empty = {
        "status": "NO_DATA", "games": 0, "v1_total_mae": None,
        "v3_total_mae": None, "v3_minus_v1_total_mae": None,
        "delta_ci95_low": None, "delta_ci95_high": None,
        "v1_margin_mae": None, "v3_margin_mae": None,
        "parameter_fitting": False,
        "method": "V1 projected total minus HOME_COURT_POINTS for confirmed non-neutral games; V1 margin unchanged",
    }
    if backtest_rows is None or backtest_rows.empty:
        return empty
    neutral_col = next((c for c in ("neutral_site_pred", "neutral_site") if c in backtest_rows.columns), None)
    if neutral_col is None:
        return {**empty, "status": "MISSING_NEUTRAL_SITE_DATA"}
    frame = backtest_rows.copy()
    flag = frame[neutral_col].astype(str).str.strip().str.lower()
    known = flag.isin({"true", "false", "1", "0", "yes", "no"})
    frame = frame.loc[known].copy()
    flag = frame[neutral_col].astype(str).str.strip().str.lower()
    neutral = flag.isin({"true", "1", "yes"})
    for column in ("projected_total", "actual_total", "projected_margin_home", "actual_margin_home"):
        if column not in frame:
            return {**empty, "status": "MISSING_REQUIRED_COLUMNS"}
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame = frame.dropna(subset=["projected_total", "actual_total", "projected_margin_home", "actual_margin_home"])
    if frame.empty:
        return {**empty, "status": "NO_CONFIRMED_NEUTRAL_SITE_GAMES"}
    neutral = neutral.loc[frame.index]
    frame["_v3_projected_total"] = frame["projected_total"] - (~neutral).astype(float) * 2.5
    frame["_v1_total_abs_error"] = (frame["projected_total"] - frame["actual_total"]).abs()
    frame["_v3_total_abs_error"] = (frame["_v3_projected_total"] - frame["actual_total"]).abs()
    frame["_margin_abs_error"] = (frame["projected_margin_home"] - frame["actual_margin_home"]).abs()
    delta = frame["_v3_total_abs_error"] - frame["_v1_total_abs_error"]
    ci = _paired_bootstrap_mean_ci(delta, seed=20261207)
    n = len(frame)
    return {
        "status": "INSUFFICIENT_SAMPLE" if n < 100 else "EVALUATION_ONLY",
        "games": n,
        "v1_total_mae": round(float(frame["_v1_total_abs_error"].mean()), 3),
        "v3_total_mae": round(float(frame["_v3_total_abs_error"].mean()), 3),
        "v3_minus_v1_total_mae": round(float(delta.mean()), 3),
        "delta_ci95_low": ci["ci_low"],
        "delta_ci95_high": ci["ci_high"],
        "v1_margin_mae": round(float(frame["_margin_abs_error"].mean()), 3),
        "v3_margin_mae": round(float(frame["_margin_abs_error"].mean()), 3),
        "non_neutral_games": int((~neutral).sum()),
        "neutral_games": int(neutral.sum()),
        "parameter_fitting": False,
        "uncertainty_method": "paired_game_bootstrap_percentile_95pct",
        "method": "V1 projected total minus 2.5 points for confirmed non-neutral games; V1 projected margin unchanged; unknown venue status excluded",
    }


def evaluate_market_probability_history(market_history_path: Path, settled_results: pd.DataFrame, market_variant: str = "main"):
    """Score one latest pre-tip observation per book, then one median market row per game.

    Only full-game markets are eligible because the settled-results archive does not
    retain first-half scores. Main and alternate lines are scored separately so
    alternate prices cannot contaminate featured-market calibration diagnostics.
    """
    detail_columns = [
        "model_version", "game_id", "date", "matchup", "market", "line",
        "model_probability", "outcome", "books", "snapshot_at", "snapshot_basis",
        "market_variant", "orientation_reversed",
    ]
    summary_columns = [
        "model_version", "market", "market_variant", "observations", "pushes_excluded",
        "brier_score", "log_loss", "mean_predicted_probability",
        "observed_win_rate", "probability_bias", "median_books",
        "status", "parameter_fitting",
    ]
    empty_detail = pd.DataFrame(columns=detail_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    if not market_history_path.exists() or settled_results is None or settled_results.empty:
        return empty_detail, empty_summary
    try:
        market = pd.read_csv(market_history_path)
    except Exception:
        return empty_detail, empty_summary
    if market.empty:
        return empty_detail, empty_summary
    variant = str(market_variant or "main").strip().lower()
    if variant not in ("main", "alternate", "all"):
        raise ValueError("market_variant must be 'main', 'alternate', or 'all'")
    if variant == "alternate" and "is_alternate_line" not in market.columns:
        return empty_detail, empty_summary
    if "is_alternate_line" in market.columns and variant != "all":
        is_alternate = market["is_alternate_line"].astype(str).str.strip().str.lower().isin(
            ("true", "1", "yes", "y")
        )
        market = market[is_alternate if variant == "alternate" else ~is_alternate].copy()
        if market.empty:
            return empty_detail, empty_summary

    required_market = {
        "date", "captured_at", "home_team", "away_team", "book",
        "period", "market", "side", "model_probability", "model_version",
    }
    required_results = {
        "home_score", "away_score",
    }
    if not required_market.issubset(market.columns) or not required_results.issubset(settled_results.columns):
        return empty_detail, empty_summary

    results = settled_results.copy()
    results["home_score"] = pd.to_numeric(results["home_score"], errors="coerce")
    results["away_score"] = pd.to_numeric(results["away_score"], errors="coerce")
    results = results.dropna(subset=["home_score", "away_score"])
    results = results[(results["home_score"] > 0) & (results["away_score"] > 0)].copy()
    if results.empty:
        return empty_detail, empty_summary

    result_dates = results.get("date_result", results.get("date_pred", pd.Series("", index=results.index)))
    results["_local_date"] = pd.to_datetime(result_dates, errors="coerce").dt.strftime("%Y-%m-%d")
    results["_home_key"] = results.apply(
        lambda row: _norm_team(_first_present_text(row, "home_team_result", "home_team_pred")), axis=1
    )
    results["_away_key"] = results.apply(
        lambda row: _norm_team(_first_present_text(row, "away_team_result", "away_team_pred")), axis=1
    )
    results["_game_key"] = (
        results["_local_date"].fillna("") + "|" + results["_home_key"] + "|" + results["_away_key"]
    )
    results["_event_key"] = results.apply(
        lambda row: "|".join([row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])])
        if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )
    results = results[results["_game_key"].str.count(r"\|") == 2].drop_duplicates("_game_key", keep="last")
    if results.empty:
        return empty_detail, empty_summary

    market["_game_start_utc"] = pd.to_datetime(market["date"], format="mixed", utc=True, errors="coerce")
    market["_captured_utc"] = pd.to_datetime(market["captured_at"], format="mixed", utc=True, errors="coerce")
    market = market.dropna(subset=["_game_start_utc", "_captured_utc"]).copy()
    market = market[market["_captured_utc"] < market["_game_start_utc"]].copy()
    if market.empty:
        return empty_detail, empty_summary
    market["_local_date"] = (
        market["_game_start_utc"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    market["_home_key"] = market["home_team"].map(_norm_team)
    market["_away_key"] = market["away_team"].map(_norm_team)
    market["_ordered_game_key"] = (
        market["_local_date"].fillna("") + "|" + market["_home_key"] + "|" + market["_away_key"]
    )
    market["_event_key"] = market.apply(
        lambda row: "|".join([row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])])
        if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )

    market["period"] = market["period"].astype(str).str.lower()
    market["market"] = market["market"].astype(str).str.lower()
    market["side"] = market["side"].astype(str).str.lower()
    allowed = {
        ("spread", "home"),
        ("total", "over"),
        ("moneyline", "home"),
        ("team_total_home", "over"),
        ("team_total_away", "over"),
    }
    market = market[
        (market["period"] == "ft")
        & market.apply(lambda row: (row["market"], row["side"]) in allowed, axis=1)
    ].copy()
    if market.empty:
        return empty_detail, empty_summary

    result_event_counts = results.groupby("_event_key")["_game_key"].nunique()
    unique_result_event_keys = set(result_event_counts[result_event_counts == 1].index)
    event_to_result_key = (
        results[results["_event_key"].isin(unique_result_event_keys)]
        .drop_duplicates("_event_key")
        .set_index("_event_key")["_game_key"].to_dict()
    )
    result_game_keys = set(results["_game_key"])
    market["_orientation_reversed"] = False
    market["_game_key"] = market["_ordered_game_key"]
    for index, row in market.iterrows():
        if row["_ordered_game_key"] in result_game_keys:
            continue
        if (
            row["market"] == "moneyline" and row["side"] == "home"
            and row["_event_key"] in event_to_result_key
        ):
            market.at[index, "_game_key"] = event_to_result_key[row["_event_key"]]
            market.at[index, "_orientation_reversed"] = True
    market = market[market["_game_key"].isin(result_game_keys)].copy()
    if market.empty:
        return empty_detail, empty_summary

    market["model_probability"] = pd.to_numeric(market["model_probability"], errors="coerce")
    market = market[
        market["model_probability"].notna()
        & market["model_probability"].between(0.0, 1.0)
    ].copy()
    market["_score_probability"] = market["model_probability"].where(
        ~market["_orientation_reversed"], 1.0 - market["model_probability"]
    )
    market["book"] = market["book"].fillna("UNKNOWN_BOOK").astype(str)
    market["line"] = pd.to_numeric(market.get("line"), errors="coerce")
    if "home_handicap_line" in market:
        market["home_handicap_line"] = pd.to_numeric(market["home_handicap_line"], errors="coerce")
    else:
        market["home_handicap_line"] = pd.NA
    market["_selected_line"] = market["line"]
    spread_mask = market["market"] == "spread"
    market.loc[spread_mask, "_selected_line"] = market.loc[spread_mask, "home_handicap_line"].where(
        market.loc[spread_mask, "home_handicap_line"].notna(),
        market.loc[spread_mask, "line"],
    )
    market = market[
        (market["market"] == "moneyline") | market["_selected_line"].notna()
    ].copy()
    if market.empty:
        return empty_detail, empty_summary

    # Keep the last captured pre-tip quote from each book; then collapse to one
    # median probability/line per game, model and market to avoid snapshot/book inflation.
    market = market.sort_values("_captured_utc", kind="stable").drop_duplicates(
        ["_game_key", "model_version", "market", "side", "book"], keep="last"
    )
    grouped = market.groupby(
        ["_game_key", "model_version", "market", "side"], dropna=False, sort=False
    )
    result_lookup = results.set_index("_game_key", drop=False)
    detail_rows = []
    for (game_key, model_version, market_name, side), group in grouped:
        if game_key not in result_lookup.index:
            continue
        result = result_lookup.loc[game_key]
        if isinstance(result, pd.DataFrame):
            result = result.iloc[-1]
        # Probabilities from different books are only comparable at the same line.
        # Select the most widely quoted line (ties: closest to the cross-book median),
        # then score the median probability from books offering that exact line.
        line_values = group["_selected_line"].dropna()
        if market_name != "moneyline":
            line_counts = group.groupby("_selected_line")["book"].nunique()
            max_books = int(line_counts.max())
            candidate_lines = [float(value) for value in line_counts[line_counts == max_books].index]
            median_line = float(line_values.median())
            selected_line = min(candidate_lines, key=lambda value: (abs(value - median_line), value))
            group = group[group["_selected_line"] == selected_line].copy()
            line = selected_line
        else:
            line = None
        probability = float(group["_score_probability"].median())
        margin = float(result["home_score"] - result["away_score"])
        total = float(result["home_score"] + result["away_score"])
        home_score, away_score = float(result["home_score"]), float(result["away_score"])
        if market_name == "spread":
            difference = margin + line
        elif market_name == "total":
            difference = total - line
        elif market_name == "moneyline":
            difference = margin
        elif market_name == "team_total_home":
            difference = home_score - line
        else:
            difference = away_score - line
        outcome = None if abs(difference) < 1e-9 else 1 if difference > 0 else 0
        detail_rows.append({
            "model_version": str(model_version),
            "game_id": _first_present_text(result, "game_id"),
            "date": _first_present_text(result, "date_result", "date_pred"),
            "matchup": (
                f"{_first_present_text(result, 'away_team_result', 'away_team_pred')} @ "
                f"{_first_present_text(result, 'home_team_result', 'home_team_pred')}"
            ),
            "market": str(market_name),
            "line": round(line, 3) if line is not None else None,
            "model_probability": round(probability, 6),
            "outcome": outcome,
            "books": int(group["book"].nunique()),
            "snapshot_at": group["_captured_utc"].max().isoformat(),
            "snapshot_basis": "LATEST_PROVIDER_CAPTURED_PRETIP_PER_BOOK; MEDIAN_ACROSS_BOOKS",
            "market_variant": variant,
            "orientation_reversed": bool(group["_orientation_reversed"].any()),
        })

    detail = pd.DataFrame(detail_rows, columns=detail_columns)
    if detail.empty:
        return empty_detail, empty_summary
    summary_rows = []
    for (model_version, market_name), group in detail.groupby(["model_version", "market"], sort=True):
        scored = group[group["outcome"].notna()].copy()
        n = len(scored)
        if n:
            probabilities = scored["model_probability"].astype(float).clip(1e-6, 1.0 - 1e-6)
            outcomes = scored["outcome"].astype(float)
            brier = float(((scored["model_probability"].astype(float) - outcomes) ** 2).mean())
            log_loss = float((-(outcomes * probabilities.map(math.log)
                                + (1.0 - outcomes) * (1.0 - probabilities).map(math.log))).mean())
            mean_probability = float(scored["model_probability"].mean())
            observed_rate = float(outcomes.mean())
        else:
            brier = log_loss = mean_probability = observed_rate = None
        summary_rows.append({
            "model_version": str(model_version),
            "market": str(market_name),
            "market_variant": variant,
            "observations": n,
            "pushes_excluded": int(group["outcome"].isna().sum()),
            "brier_score": round(brier, 6) if brier is not None else None,
            "log_loss": round(log_loss, 6) if log_loss is not None else None,
            "mean_predicted_probability": round(mean_probability, 6) if mean_probability is not None else None,
            "observed_win_rate": round(observed_rate, 6) if observed_rate is not None else None,
            "probability_bias": round(mean_probability - observed_rate, 6) if n else None,
            "median_books": round(float(group["books"].median()), 2),
            "status": "INSUFFICIENT_SAMPLE" if n < 100 else "EVALUATION_ONLY",
            "parameter_fitting": False,
        })
    return detail, pd.DataFrame(summary_rows, columns=summary_columns)


def build_backtest_diagnostics(joined: pd.DataFrame) -> pd.DataFrame:
    """Descriptive error segments using each model's own pregame projections."""
    columns = [
        "model_version", "segment_type", "segment", "games",
        "margin_mae", "margin_bias", "total_mae", "total_bias",
        "minimum_games_for_interpretation",
    ]
    if joined is None or joined.empty:
        return pd.DataFrame(columns=columns)

    work = joined.copy()
    work["tip_bucket"] = work.get(
        "tip_time_pred", pd.Series("", index=work.index)
    ).map(_tip_time_bucket)

    model_specs = [
        ("original_baseline_v1", "projected_margin_home", "projected_total",
         "margin_error_home", "total_error"),
    ]
    if {"v2_margin_error_home", "v2_total_error"}.issubset(work.columns):
        legacy_label = "experimental_interaction_v2"
        if "v2_model" in work and work["v2_model"].notna().any():
            legacy_label = str(work["v2_model"].dropna().iloc[0])
        legacy_margin_projection = (
            "v2_projected_margin_home" if "v2_projected_margin_home" in work
            else "projected_margin_home"
        )
        legacy_total_projection = (
            "v2_projected_total" if "v2_projected_total" in work
            else "projected_total"
        )
        model_specs.append((
            legacy_label, legacy_margin_projection, legacy_total_projection,
            "v2_margin_error_home", "v2_total_error",
        ))

    for margin_projection in [
        col for col in work.columns
        if col.startswith("v2model_") and col.endswith("_projected_margin_home")
    ]:
        prefix = margin_projection[:-len("projected_margin_home")]
        total_projection = prefix + "projected_total"
        margin_error = prefix + "margin_error_home"
        total_error = prefix + "total_error"
        model_column = prefix + "model"
        if not {total_projection, margin_error, total_error}.issubset(work.columns):
            continue
        label = (
            str(work[model_column].dropna().iloc[0])
            if model_column in work and work[model_column].notna().any()
            else prefix.removeprefix("v2model_").rstrip("_")
        )
        model_specs.append((label, margin_projection, total_projection,
                            margin_error, total_error))

    output = []
    for model, projected_margin_col, projected_total_col, margin_error_col, total_error_col in model_specs:
        required = {projected_margin_col, projected_total_col, margin_error_col, total_error_col}
        if not required.issubset(work.columns):
            continue
        model_rows = work.dropna(subset=list(required)).copy()
        if model_rows.empty:
            continue
        margin = pd.to_numeric(model_rows[projected_margin_col], errors="coerce").abs()
        total = pd.to_numeric(model_rows[projected_total_col], errors="coerce")
        model_rows["margin_band"] = pd.cut(
            margin, bins=[-0.001, 3, 7, 12, float("inf")],
            labels=["UNDER_3", "3_TO_7", "7_TO_12", "12_PLUS"],
        ).astype("string").fillna("UNKNOWN")
        model_rows["total_band"] = pd.cut(
            total, bins=[-float("inf"), 135, 150, 165, float("inf")],
            labels=["UNDER_135", "135_TO_150", "150_TO_165", "165_PLUS"],
        ).astype("string").fillna("UNKNOWN")
        specs = [
            ("tip_time_bucket", "tip_bucket"),
            ("absolute_projected_margin", "margin_band"),
            ("projected_total_band", "total_band"),
        ]
        for segment_type, field in specs:
            for segment, group in model_rows.groupby(field, dropna=False, observed=True):
                if pd.isna(segment) or str(segment) == "UNKNOWN":
                    continue
                output.append({
                    "model_version": model,
                    "segment_type": segment_type,
                    "segment": str(segment),
                    "games": int(len(group)),
                    "margin_mae": round(float(pd.to_numeric(group[margin_error_col]).abs().mean()), 3),
                    "margin_bias": round(float(pd.to_numeric(group[margin_error_col]).mean()), 3),
                    "total_mae": round(float(pd.to_numeric(group[total_error_col]).abs().mean()), 3),
                    "total_bias": round(float(pd.to_numeric(group[total_error_col]).mean()), 3),
                    "minimum_games_for_interpretation": 30,
                })
    return pd.DataFrame(output, columns=columns)


def _first_present_text(row, *columns):
    """Choose the first non-empty text value without truth-testing pandas NA."""
    for column in columns:
        value = row.get(column)
        if value is None:
            continue
        try:
            if pd.isna(value):
                continue
        except (TypeError, ValueError):
            pass
        text = str(value).strip()
        if text and text.lower() not in ("nan", "none", "<na>"):
            return text
    return ""


def build_backtest_outliers(joined: pd.DataFrame, limit_per_group: int = 5) -> pd.DataFrame:
    """Return the largest settled projection misses for review, never for tuning."""
    columns = [
        "model_version", "metric", "game_id", "date", "tip_time",
        "matchup", "projected", "actual", "signed_error", "absolute_error", "score_source",
    ]
    if joined is None or joined.empty or limit_per_group < 1:
        return pd.DataFrame(columns=columns)
    work = joined.copy()
    specs = [
        ("original_baseline_v1", "margin", "projected_margin_home", "actual_margin_home", "margin_error_home"),
        ("original_baseline_v1", "total", "projected_total", "actual_total", "total_error"),
    ]
    if {"v2_projected_margin_home", "v2_margin_error_home",
        "v2_projected_total", "v2_total_error"}.issubset(work.columns):
        legacy_label = (
            str(work["v2_model"].dropna().iloc[0])
            if "v2_model" in work and work["v2_model"].notna().any()
            else "experimental_interaction_v2"
        )
        specs.extend([
            (legacy_label, "margin", "v2_projected_margin_home", "actual_margin_home", "v2_margin_error_home"),
            (legacy_label, "total", "v2_projected_total", "actual_total", "v2_total_error"),
        ])
    for margin_projection in [
        col for col in work.columns
        if col.startswith("v2model_") and col.endswith("_projected_margin_home")
    ]:
        prefix = margin_projection[:-len("projected_margin_home")]
        total_projection = prefix + "projected_total"
        margin_error = prefix + "margin_error_home"
        total_error = prefix + "total_error"
        model_column = prefix + "model"
        label = (
            str(work[model_column].dropna().iloc[0])
            if model_column in work and work[model_column].notna().any()
            else prefix.removeprefix("v2model_").rstrip("_")
        )
        specs.extend([
            (label, "margin", margin_projection, "actual_margin_home", margin_error),
            (label, "total", total_projection, "actual_total", total_error),
        ])
    output = []
    for model, metric, projected_col, actual_col, error_col in specs:
        if any(column not in work for column in (projected_col, actual_col, error_col)):
            continue
        group = work.copy()
        for column in (projected_col, actual_col, error_col):
            group[column] = pd.to_numeric(group[column], errors="coerce")
        group = group.dropna(subset=[projected_col, actual_col, error_col])
        if group.empty:
            continue
        group["_absolute_error"] = group[error_col].abs()
        group = group.sort_values("_absolute_error", ascending=False).head(limit_per_group)
        for _, row in group.iterrows():
            home = _first_present_text(row, "home_team_result", "home_team_pred")
            away = _first_present_text(row, "away_team_result", "away_team_pred")
            output.append({
                "model_version": model,
                "metric": metric,
                "game_id": _first_present_text(row, "game_id"),
                "date": _first_present_text(row, "date_result", "date_pred"),
                "tip_time": _first_present_text(row, "tip_time_result", "tip_time_pred"),
                "matchup": f"{away} @ {home}",
                "projected": round(float(row[projected_col]), 3),
                "actual": round(float(row[actual_col]), 3),
                # evaluate_backtest stores projected-minus-actual for bias;
                # this review-facing field is explicitly actual-minus-projected.
                "signed_error": round(-float(row[error_col]), 3),
                "absolute_error": round(float(row["_absolute_error"]), 3),
                "score_source": _first_present_text(row, "source"),
            })
    return pd.DataFrame(output, columns=columns)


def evaluate_market_favorite_accuracy(
    market_history_path: Path, settled_results: pd.DataFrame,
):
    """Benchmark no-vig market probabilities against settled home/away orientation.

    Provider IDs may differ and provider home/away ordering may be reversed.
    Shared IDs are preferred; otherwise events are joined by ET date and an
    unordered normalized team pair. Reversed provider orientation is inverted
    before scoring against the canonical settled-result home team.
    """
    detail_columns = [
        "game_id", "market_source_game_id", "market_match_basis",
        "market_orientation_reversed", "date", "matchup", "book_count",
        "median_home_no_vig_probability", "market_favorite", "actual_winner",
        "actual_home_win", "favorite_won", "latest_pregame_capture_utc",
        "latest_provider_quote_update_utc",
    ]
    summary_columns = [
        "games", "favorites_won", "favorites_lost", "favorite_accuracy_pct",
        "median_books_per_game", "status", "method", "post_tip_quotes_excluded",
        "games_matched_by_game_id", "games_matched_by_date_home_away",
        "unmatched_model_games", "unmatched_market_games", "missing_book_rows",
        "invalid_odds_format_rows", "games_with_reversed_market_orientation",
        "orientation_mismatch_books_excluded",
    ]
    empty_detail = pd.DataFrame(columns=detail_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    if not market_history_path.exists() or settled_results is None or settled_results.empty:
        return empty_detail, empty_summary
    try:
        market = pd.read_csv(market_history_path, dtype={"game_id": "string"})
    except Exception:
        return empty_detail, empty_summary
    required_market = {
        "game_id", "book", "period", "market", "side", "odds",
        "odds_format", "date", "captured_at",
    }
    if market.empty or not required_market.issubset(market.columns):
        return empty_detail, empty_summary
    if not {"game_id", "home_score", "away_score"}.issubset(settled_results.columns):
        return empty_detail, empty_summary

    results = settled_results.copy()
    results["game_id"] = results["game_id"].map(_game_key)
    if "status" in results:
        results = results[results["status"].astype(str).str.lower().str.contains("final", na=False)]
    results["home_score"] = pd.to_numeric(results["home_score"], errors="coerce")
    results["away_score"] = pd.to_numeric(results["away_score"], errors="coerce")
    results = results.dropna(subset=["game_id", "home_score", "away_score"])
    results = results[
        (results["home_score"] > 0) & (results["away_score"] > 0)
        & (results["home_score"] != results["away_score"])
    ].copy()
    if results.empty:
        return empty_detail, empty_summary

    result_dates = results.get(
        "date_result", results.get("date_pred", results.get("date", pd.Series("", index=results.index)))
    )
    results["_local_date"] = pd.to_datetime(result_dates, errors="coerce").dt.strftime("%Y-%m-%d")
    results["_home_key"] = results.apply(
        lambda row: _norm_team(_first_present_text(row, "home_team_result", "home_team_pred", "home_team")),
        axis=1,
    )
    results["_away_key"] = results.apply(
        lambda row: _norm_team(_first_present_text(row, "away_team_result", "away_team_pred", "away_team")),
        axis=1,
    )
    results["_event_key"] = results.apply(
        lambda row: "|".join([row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])])
        if pd.notna(row["_local_date"]) and str(row["_local_date"]).strip() and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )
    results = results.drop_duplicates("game_id", keep="last")

    for team_column in ("home_team", "away_team"):
        if team_column not in market.columns:
            market[team_column] = ""
    market["game_id"] = market["game_id"].map(_game_key)
    market["period"] = market["period"].astype(str).str.lower().str.strip()
    market["market"] = market["market"].astype(str).str.lower().str.strip()
    market["side"] = market["side"].astype(str).str.lower().str.strip()
    market = market[
        (market["period"] == "ft") & (market["market"] == "moneyline")
        & market["side"].isin(["home", "away"])
    ].copy()
    if market.empty:
        return empty_detail, empty_summary

    market["_start"] = pd.to_datetime(market["date"], format="mixed", utc=True, errors="coerce")
    market["_provider_captured"] = pd.to_datetime(
        market["captured_at"], format="mixed", utc=True, errors="coerce"
    )
    historical_raw = (
        market["historical_snapshot_at"] if "historical_snapshot_at" in market
        else pd.Series(pd.NA, index=market.index)
    )
    market["_historical_snapshot"] = pd.to_datetime(
        historical_raw, format="mixed", utc=True, errors="coerce"
    )
    market["_captured"] = market["_historical_snapshot"].where(
        market["_historical_snapshot"].notna(), market["_provider_captured"]
    )
    before_time_filter = len(market)
    market = market.dropna(subset=["_start", "_captured"]).copy()
    # A historical quote cannot have been updated after the archived snapshot
    # that supposedly contained it. Reject inconsistent source rows.
    future_provider_update = (
        market["_historical_snapshot"].notna()
        & market["_provider_captured"].notna()
        & market["_provider_captured"].gt(market["_historical_snapshot"])
    )
    market = market[~future_provider_update].copy()
    market = market[market["_captured"] < market["_start"]].copy()
    post_tip_excluded = before_time_filter - len(market)
    market["_local_date"] = (
        market["_start"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    market["_home_key"] = market["home_team"].map(_norm_team)
    market["_away_key"] = market["away_team"].map(_norm_team)
    market["_event_key"] = market.apply(
        lambda row: "|".join([row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])])
        if row["_local_date"] and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )

    shared_ids = set(results["game_id"]) & set(market["game_id"])
    results["_match_key"] = [
        f"id:{gid}" if gid in shared_ids else f"event:{event}" if event else f"id:{gid}"
        for gid, event in zip(results["game_id"], results["_event_key"])
    ]
    results["_match_basis"] = [
        "game_id" if gid in shared_ids else "date_home_away_unordered" if event else "unmatched"
        for gid, event in zip(results["game_id"], results["_event_key"])
    ]
    market["_match_key"] = [
        f"id:{gid}" if gid in shared_ids else f"event:{event}" if event else f"id:{gid}"
        for gid, event in zip(market["game_id"], market["_event_key"])
    ]
    market["_match_basis"] = [
        "game_id" if gid in shared_ids else "date_home_away_unordered" if event else "unmatched"
        for gid, event in zip(market["game_id"], market["_event_key"])
    ]
    all_result_keys, all_market_keys = set(results["_match_key"]), set(market["_match_key"])
    unmatched_model_games = len(all_result_keys - all_market_keys)
    unmatched_market_games = len(all_market_keys - all_result_keys)

    ambiguous_market = set(
        market.loc[market["_match_basis"] != "game_id"]
        .groupby("_match_key")["game_id"].nunique()
        .loc[lambda counts: counts > 1].index
    )
    ambiguous_results = set(
        results.loc[results["_match_basis"] != "game_id"]
        .groupby("_match_key")["game_id"].nunique()
        .loc[lambda counts: counts > 1].index
    )
    ambiguous = ambiguous_market | ambiguous_results
    if ambiguous:
        market = market[~market["_match_key"].isin(ambiguous)].copy()
        results = results[~results["_match_key"].isin(ambiguous)].copy()
    market = market[market["_match_key"].isin(set(results["_match_key"]))].copy()
    if market.empty:
        summary = pd.DataFrame([{
            "games": 0, "favorites_won": 0, "favorites_lost": 0,
            "favorite_accuracy_pct": None, "median_books_per_game": None,
            "status": "NO_MATCHING_SETTLED_GAMES",
            "method": "PAIRED_BOOK_NO_VIG_MEDIAN_HOME_PROBABILITY; ID_OR_ET_DATE_UNORDERED_TEAMS",
            "post_tip_quotes_excluded": post_tip_excluded,
            "games_matched_by_game_id": 0, "games_matched_by_date_home_away": 0,
            "unmatched_model_games": unmatched_model_games,
            "unmatched_market_games": unmatched_market_games,
            "missing_book_rows": 0, "invalid_odds_format_rows": 0,
            "games_with_reversed_market_orientation": 0,
            "orientation_mismatch_books_excluded": 0,
        }], columns=summary_columns)
        return empty_detail, summary

    market["book"] = market["book"].astype("string").str.strip()
    missing_book_rows = int((market["book"].isna() | market["book"].fillna("").eq("")).sum())
    market = market[market["book"].notna() & market["book"].ne("")].copy()
    market["odds"] = pd.to_numeric(market["odds"], errors="coerce")
    fmt = market["odds_format"].astype("string").str.strip().str.lower()
    source = market.get("source", pd.Series("", index=market.index)).astype("string").str.lower()
    missing_fmt = fmt.isna() | fmt.isin(["", "nan", "none", "<na>"])
    fmt.loc[missing_fmt & source.str.contains("hoopsapi", na=False)] = "decimal"
    fmt.loc[missing_fmt & source.str.contains("odds api", na=False)] = "american"
    market["odds_format"] = fmt
    invalid_odds_format_rows = int(
        (~market["odds_format"].isin(["american", "decimal"])).sum()
        + market["odds"].isna().sum()
    )
    market = market[
        market["odds"].notna() & market["odds_format"].isin(["american", "decimal"])
    ].copy()
    market = market.sort_values("_captured", kind="stable").drop_duplicates(
        ["_match_key", "book", "side"], keep="last"
    )

    result_lookup = results.set_index("_match_key", drop=False)
    paired = []
    orientation_mismatch_books_excluded = 0
    for (match_key, book), group in market.groupby(["_match_key", "book"], sort=False):
        if match_key not in result_lookup.index:
            continue
        result = result_lookup.loc[match_key]
        if isinstance(result, pd.DataFrame):
            result = result.iloc[-1]
        result_home, result_away = result["_home_key"], result["_away_key"]
        market_home = _first_present_text(group.iloc[0], "_home_key")
        market_away = _first_present_text(group.iloc[0], "_away_key")
        if market_home == result_home and market_away == result_away:
            reversed_orientation = False
        elif market_home == result_away and market_away == result_home:
            reversed_orientation = True
        else:
            orientation_mismatch_books_excluded += 1
            continue

        quotes = {}
        for side in ("home", "away"):
            side_rows = group[group["side"] == side]
            if side_rows.empty:
                continue
            row = side_rows.iloc[-1]
            price = float(row["odds"])
            odds_format = str(row["odds_format"]).lower()
            try:
                if odds_format == "american":
                    if price == 0:
                        continue
                    implied = (-price) / (-price + 100.0) if price < 0 else 100.0 / (price + 100.0)
                elif odds_format == "decimal":
                    if price <= 1.0:
                        continue
                    implied = 1.0 / price
                else:
                    continue
            except (ValueError, ZeroDivisionError, OverflowError):
                continue
            if math.isfinite(implied) and 0.0 < implied < 1.0:
                quotes[side] = (implied, row["_captured"], row["_provider_captured"])
        if set(quotes) == {"home", "away"}:
            total = quotes["home"][0] + quotes["away"][0]
            if total > 0:
                provider_home_probability = quotes["home"][0] / total
                result_home_probability = (
                    1.0 - provider_home_probability if reversed_orientation
                    else provider_home_probability
                )
                paired.append({
                    "_match_key": match_key, "book": book,
                    "market_source_game_id": _first_present_text(group.iloc[-1], "game_id"),
                    "market_match_basis": _first_present_text(group.iloc[-1], "_match_basis"),
                    "home_probability": result_home_probability,
                    "orientation_reversed": reversed_orientation,
                    "captured": max(quotes["home"][1], quotes["away"][1]),
                    "provider_captured": max(
                        [quote[2] for quote in quotes.values() if pd.notna(quote[2])]
                    ) if any(pd.notna(quote[2]) for quote in quotes.values()) else pd.NaT,
                })

    if not paired:
        summary = pd.DataFrame([{
            "games": 0, "favorites_won": 0, "favorites_lost": 0,
            "favorite_accuracy_pct": None, "median_books_per_game": None,
            "status": "NO_PAIRED_MONEYLINE_QUOTES",
            "method": "PAIRED_BOOK_NO_VIG_MEDIAN_HOME_PROBABILITY; ID_OR_ET_DATE_UNORDERED_TEAMS",
            "post_tip_quotes_excluded": post_tip_excluded,
            "games_matched_by_game_id": int(market.loc[market["_match_basis"] == "game_id", "_match_key"].nunique()),
            "games_matched_by_date_home_away": int(market.loc[market["_match_basis"] != "game_id", "_match_key"].nunique()),
            "unmatched_model_games": unmatched_model_games,
            "unmatched_market_games": unmatched_market_games,
            "missing_book_rows": missing_book_rows,
            "invalid_odds_format_rows": invalid_odds_format_rows,
            "games_with_reversed_market_orientation": 0,
            "orientation_mismatch_books_excluded": orientation_mismatch_books_excluded,
        }], columns=summary_columns)
        return empty_detail, summary

    paired_frame = pd.DataFrame(paired)
    details = []
    for match_key, group in paired_frame.groupby("_match_key", sort=False):
        result = result_lookup.loc[match_key]
        if isinstance(result, pd.DataFrame):
            result = result.iloc[-1]
        home_probability = float(group["home_probability"].median())
        if abs(home_probability - 0.5) < 1e-12:
            continue
        favorite = "home" if home_probability > 0.5 else "away"
        actual = "home" if float(result["home_score"]) > float(result["away_score"]) else "away"
        home_team = _first_present_text(result, "home_team_result", "home_team_pred", "home_team")
        away_team = _first_present_text(result, "away_team_result", "away_team_pred", "away_team")
        date = _first_present_text(result, "date_result", "date_pred", "date")
        market_source_ids = sorted(set(group["market_source_game_id"].astype(str)))
        details.append({
            "game_id": _first_present_text(result, "game_id"),
            "market_source_game_id": ";".join(market_source_ids),
            "market_match_basis": _first_present_text(group.iloc[0], "market_match_basis"),
            "market_orientation_reversed": bool(group["orientation_reversed"].any()),
            "date": date, "matchup": f"{away_team} @ {home_team}",
            "book_count": int(group["book"].nunique()),
            "median_home_no_vig_probability": round(home_probability, 6),
            "market_favorite": favorite, "actual_winner": actual,
            "actual_home_win": int(actual == "home"),
            "favorite_won": int(favorite == actual),
            "latest_pregame_capture_utc": group["captured"].max().isoformat(),
            "latest_provider_quote_update_utc": (
                group["provider_captured"].max().isoformat()
                if group["provider_captured"].notna().any() else None
            ),
        })

    detail = pd.DataFrame(details, columns=detail_columns)
    n = len(detail)
    wins = int(detail["favorite_won"].sum()) if n else 0
    summary = pd.DataFrame([{
        "games": n, "favorites_won": wins, "favorites_lost": n-wins,
        "favorite_accuracy_pct": round(100.0*wins/n, 2) if n else None,
        "median_books_per_game": round(float(detail["book_count"].median()), 2) if n else None,
        "status": "EVALUATION_ONLY" if n >= 100 else "INSUFFICIENT_SAMPLE",
        "method": "PAIRED_BOOK_NO_VIG_MEDIAN_HOME_PROBABILITY; ID_OR_ET_DATE_UNORDERED_TEAMS; ORIENTATION_CORRECTED",
        "post_tip_quotes_excluded": post_tip_excluded,
        "games_matched_by_game_id": int(detail["market_match_basis"].eq("game_id").sum()),
        "games_matched_by_date_home_away": int(detail["market_match_basis"].ne("game_id").sum()),
        "unmatched_model_games": unmatched_model_games,
        "unmatched_market_games": unmatched_market_games,
        "missing_book_rows": missing_book_rows,
        "invalid_odds_format_rows": invalid_odds_format_rows,
        "games_with_reversed_market_orientation": int(detail["market_orientation_reversed"].sum()),
        "orientation_mismatch_books_excluded": orientation_mismatch_books_excluded,
    }], columns=summary_columns)
    return detail, summary


MODEL_MARKET_KEY_FIELDS = (
    "game_id", "date", "model_version", "book", "period", "market",
    "side", "line", "odds", "captured_at",
)


def append_model_market_history(path: Path, evaluations: list[dict]) -> pd.DataFrame:
    """Append immutable model-vs-market snapshots without overwriting prior runs.

    Each V1/V2 row retains its own market, book, side, price, capture timestamp,
    model probability and EV. Repeated workflow runs with identical snapshots
    are idempotent; later prices/timestamps remain separate observations.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame(evaluations)
    if path.exists():
        old = pd.read_csv(path)
        combined = pd.concat([old, new], ignore_index=True)
    else:
        combined = new
    if combined.empty:
        return combined
    keys = [field for field in MODEL_MARKET_KEY_FIELDS if field in combined.columns]
    if not keys:
        raise ValueError("Model market history requires identifying snapshot fields")
    combined = combined.drop_duplicates(subset=keys, keep="first")
    combined.to_csv(path, index=False)
    return combined


def build_model_comparison(projections: list[dict], captured_at_utc: str) -> pd.DataFrame:
    """Create a per-game V1/V2 pregame comparison without changing either model."""
    rows = []
    for p in projections:
        if str(p.get("pregame_eligible", True)).lower() not in ("true", "1", "yes"):
            continue
        v2_margin = p.get("v2_projected_margin_home")
        v2_total = p.get("v2_projected_total")
        rows.append({
            "game_id": p.get("game_id"),
            "date": p.get("date"),
            "tip_time": p.get("tip_time"),
            "home_team": p.get("home_team"),
            "away_team": p.get("away_team"),
            "captured_at_utc": captured_at_utc,
            "v1_projected_home": p.get("projected_home"),
            "v1_projected_away": p.get("projected_away"),
            "v1_projected_margin_home": p.get("projected_margin_home"),
            "v1_projected_total": p.get("projected_total"),
            "v2_projected_home": p.get("v2_projected_home"),
            "v2_projected_away": p.get("v2_projected_away"),
            "v2_projected_margin_home": v2_margin,
            "v2_projected_total": v2_total,
            "v2_minus_v1_margin": (
                round(float(v2_margin) - float(p["projected_margin_home"]), 3)
                if pd.notna(v2_margin) and pd.notna(p.get("projected_margin_home")) else None
            ),
            "v2_minus_v1_total": (
                round(float(v2_total) - float(p["projected_total"]), 3)
                if pd.notna(v2_total) and pd.notna(p.get("projected_total")) else None
            ),
            "comparison_status": "PAIRED" if pd.notna(v2_margin) and pd.notna(v2_total) else "MISSING_V2",
        })
    return pd.DataFrame(rows)



def evaluate_first_half_market_probability_history(
    market_history_path: Path,
    first_half_results_path: Path,
):
    """Score first-half pregame markets against the append-only ESPN halftime archive.

    Reuses the full-game market scorer after translating verified halftime scores
    into its generic score columns. Only H1 market snapshots are passed through;
    only the latest archived score revision per ESPN event is used.
    """
    detail_columns = [
        "model_version", "game_id", "date", "matchup", "market", "line",
        "model_probability", "outcome", "books", "snapshot_at", "snapshot_basis",
        "period",
    ]
    summary_columns = [
        "model_version", "market", "observations", "pushes_excluded",
        "brier_score", "log_loss", "mean_predicted_probability",
        "observed_win_rate", "probability_bias", "median_books",
        "status", "parameter_fitting", "period",
    ]
    empty_detail = pd.DataFrame(columns=detail_columns)
    empty_summary = pd.DataFrame(columns=summary_columns)
    if not market_history_path.exists() or not first_half_results_path.exists():
        return empty_detail, empty_summary
    try:
        market = pd.read_csv(market_history_path)
        results = pd.read_csv(first_half_results_path)
    except Exception:
        return empty_detail, empty_summary
    if market.empty or results.empty:
        return empty_detail, empty_summary
    if not {"period", "model_probability", "model_version"}.issubset(market.columns):
        return empty_detail, empty_summary
    required_results = {
        "event_id", "date", "home_team", "away_team",
        "home_first_half_score", "away_first_half_score", "score_basis",
    }
    if not required_results.issubset(results.columns):
        return empty_detail, empty_summary

    market["period"] = market["period"].astype(str).str.lower()
    market = market[market["period"] == "h1"].copy()
    if market.empty:
        return empty_detail, empty_summary
    # The generic evaluator's scoring logic is period-agnostic once scores are
    # supplied. Relabel only this isolated H1 subset for that internal call.
    market["period"] = "ft"

    results = results[results["score_basis"].astype(str) == "ESPN_PERIOD_1_FIRST_HALF_ONLY"].copy()
    if results.empty:
        return empty_detail, empty_summary
    results["event_id"] = results["event_id"].astype(str).str.strip()
    results = results[results["event_id"].ne("")].copy()
    if "observed_at_utc" in results.columns:
        results["_observed"] = pd.to_datetime(
            results["observed_at_utc"], utc=True, errors="coerce"
        )
        results = results.sort_values("_observed", kind="stable")
    results = results.drop_duplicates("event_id", keep="last")
    results["_game_start_utc"] = pd.to_datetime(
        results["date"], format="mixed", utc=True, errors="coerce"
    )
    results = results.dropna(subset=["_game_start_utc"]).copy()
    results["_local_date"] = (
        results["_game_start_utc"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    results["home_score"] = pd.to_numeric(
        results["home_first_half_score"], errors="coerce"
    )
    results["away_score"] = pd.to_numeric(
        results["away_first_half_score"], errors="coerce"
    )
    results = results.dropna(subset=["home_score", "away_score"])
    results = results[(results["home_score"] > 0) & (results["away_score"] > 0)]
    if results.empty:
        return empty_detail, empty_summary
    generic_results = pd.DataFrame({
        "game_id": results["event_id"],
        "date_result": results["_local_date"],
        "home_team_result": results["home_team"],
        "away_team_result": results["away_team"],
        "home_score": results["home_score"],
        "away_score": results["away_score"],
    })

    with tempfile.TemporaryDirectory() as tmp:
        isolated_market_path = Path(tmp) / "h1_market_history.csv"
        market.to_csv(isolated_market_path, index=False)
        detail, summary = evaluate_market_probability_history(
            isolated_market_path, generic_results
        )
    if detail.empty:
        return empty_detail, empty_summary
    detail["period"] = "h1"
    summary["period"] = "h1"
    return detail.reindex(columns=detail_columns), summary.reindex(columns=summary_columns)


def build_paired_market_probability_comparison(
    detail: pd.DataFrame,
    period: str = "full_game",
    minimum_review_sample: int = 100,
) -> pd.DataFrame:
    """Compare V1 with each separately named V2 version on identical settled markets.

    V2 version names can evolve (for example, v2_four_factor_*). Each V2
    version is compared independently against V1 so variants are never collapsed.
    """
    columns = [
        "period", "market", "v2_model_version", "paired_games", "v1_only", "v2_only",
        "line_mismatch", "outcome_mismatch", "v1_brier", "v2_brier",
        "v2_minus_v1_brier", "v1_log_loss", "v2_log_loss",
        "v2_minus_v1_log_loss", "v1_brier_better", "v2_brier_better",
        "status", "parameter_fitting",
    ]
    if detail is None or detail.empty:
        return pd.DataFrame(columns=columns)
    required = {
        "model_version", "game_id", "date", "market", "line",
        "model_probability", "outcome",
    }
    if not required.issubset(detail.columns):
        return pd.DataFrame(columns=columns)
    frame = detail.copy()
    frame["model_version"] = frame["model_version"].astype(str)
    v2_versions = sorted({
        value for value in frame["model_version"].unique()
        if value == "experimental_interaction_v2" or value.startswith("v2_")
    })
    if not v2_versions:
        v2_versions = ["experimental_interaction_v2"]
    frame = frame[
        (frame["model_version"] == "original_baseline_v1")
        | frame["model_version"].isin(v2_versions)
    ].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)
    frame["line"] = pd.to_numeric(frame["line"], errors="coerce")
    frame["model_probability"] = pd.to_numeric(frame["model_probability"], errors="coerce")
    frame["outcome"] = pd.to_numeric(frame["outcome"], errors="coerce")
    frame = frame.dropna(subset=[
        "game_id", "date", "market", "model_probability", "outcome"
    ])
    frame = frame[
        frame["model_probability"].between(0, 1)
        & frame["outcome"].isin([0, 1])
        & (frame["market"].eq("moneyline") | frame["line"].notna())
    ].copy()
    keys = ["game_id", "date", "market"]
    rows = []
    for market, market_frame in frame.groupby("market", sort=True):
        v1_all = market_frame[market_frame["model_version"] == "original_baseline_v1"][
            keys + ["line", "model_probability", "outcome"]
        ].copy()
        for v2_version in v2_versions:
            v1 = v1_all.copy()
            v2 = market_frame[market_frame["model_version"] == v2_version][
                keys + ["line", "model_probability", "outcome"]
            ].copy()
            duplicate_v1 = int(v1.duplicated(keys, keep=False).sum())
            duplicate_v2 = int(v2.duplicated(keys, keep=False).sum())
            v1 = v1.drop_duplicates(keys, keep=False).rename(columns={
                "line": "v1_line", "model_probability": "v1_probability", "outcome": "v1_outcome"
            })
            v2 = v2.drop_duplicates(keys, keep=False).rename(columns={
                "line": "v2_line", "model_probability": "v2_probability", "outcome": "v2_outcome"
            })
            joined = v1.merge(v2, on=keys, how="outer", indicator=True)
            v1_only = int(joined["_merge"].eq("left_only").sum()) + duplicate_v1
            v2_only = int(joined["_merge"].eq("right_only").sum()) + duplicate_v2
            common = joined[joined["_merge"] == "both"].copy()
            if market == "moneyline":
                line_match = common["v1_line"].isna() & common["v2_line"].isna()
            else:
                line_match = (
                    common["v1_line"].notna() & common["v2_line"].notna()
                    & ((common["v1_line"] - common["v2_line"]).abs() <= 1e-9)
                )
            outcome_match = common["v1_outcome"] == common["v2_outcome"]
            line_mismatch = int((~line_match).sum())
            outcome_mismatch = int((line_match & ~outcome_match).sum())
            paired = common[line_match & outcome_match].copy()
            base = {
                "period": period, "market": market, "v2_model_version": v2_version,
                "paired_games": len(paired), "v1_only": v1_only, "v2_only": v2_only,
                "line_mismatch": line_mismatch, "outcome_mismatch": outcome_mismatch,
                "parameter_fitting": False,
            }
            if paired.empty:
                rows.append({**base, "status": "INSUFFICIENT_SAMPLE"})
                continue
            y = paired["v1_outcome"].astype(float)
            p1 = paired["v1_probability"].astype(float).clip(1e-12, 1 - 1e-12)
            p2 = paired["v2_probability"].astype(float).clip(1e-12, 1 - 1e-12)
            brier1 = float(((p1 - y) ** 2).mean())
            brier2 = float(((p2 - y) ** 2).mean())
            log1 = float((-(y * p1.map(math.log) + (1 - y) * (1 - p1).map(math.log))).mean())
            log2 = float((-(y * p2.map(math.log) + (1 - y) * (1 - p2).map(math.log))).mean())
            rows.append({
                **base,
                "v1_brier": round(brier1, 6), "v2_brier": round(brier2, 6),
                "v2_minus_v1_brier": round(brier2 - brier1, 6),
                "v1_log_loss": round(log1, 6), "v2_log_loss": round(log2, 6),
                "v2_minus_v1_log_loss": round(log2 - log1, 6),
                "v1_brier_better": bool(brier1 < brier2),
                "v2_brier_better": bool(brier2 < brier1),
                "status": "INSUFFICIENT_SAMPLE" if len(paired) < minimum_review_sample else "REVIEW_ONLY",
            })
    return pd.DataFrame(rows, columns=columns)


def build_paired_market_winner_comparison(
    backtest_rows: pd.DataFrame,
    market_favorite_detail: pd.DataFrame,
) -> pd.DataFrame:
    """Compare model winner direction with the market favorite on identical games.

    This is a paired accuracy diagnostic, not an ROI, CLV, or probability
    calibration test. Each game contributes once to each eligible model version.
    """
    columns = [
        "model_version", "paired_games", "model_wins", "model_losses",
        "model_accuracy_pct", "market_favorite_wins", "market_favorite_losses",
        "market_favorite_accuracy_pct", "model_minus_market_accuracy_pp",
        "paired_accuracy_delta_ci95_low_pp", "paired_accuracy_delta_ci95_high_pp",
        "model_only_correct", "market_only_correct", "same_prediction",
        "mcnemar_exact_p_value", "status", "interpretation",
    ]
    if backtest_rows is None or market_favorite_detail is None:
        return pd.DataFrame(columns=columns)
    if backtest_rows.empty or market_favorite_detail.empty:
        return pd.DataFrame(columns=columns)
    if not {"game_id", "actual_margin_home", "projected_margin_home"}.issubset(backtest_rows.columns):
        return pd.DataFrame(columns=columns)
    if not {"game_id", "favorite_won", "market_favorite"}.issubset(market_favorite_detail.columns):
        return pd.DataFrame(columns=columns)

    market = market_favorite_detail.copy()
    market["game_id"] = market["game_id"].map(_game_key)
    market["favorite_won"] = pd.to_numeric(market["favorite_won"], errors="coerce")
    market = market.dropna(subset=["game_id", "favorite_won"])
    market = market.drop_duplicates("game_id", keep="last")
    market = market[market["favorite_won"].isin([0, 1])].copy()
    if market.empty:
        return pd.DataFrame(columns=columns)

    base = backtest_rows.copy()
    base["game_id"] = base["game_id"].map(_game_key)
    base["actual_margin_home"] = pd.to_numeric(base["actual_margin_home"], errors="coerce")
    base = base.dropna(subset=["game_id", "actual_margin_home"])
    base = base[base["actual_margin_home"] != 0].copy()
    if base.empty:
        return pd.DataFrame(columns=columns)

    model_specs = [("original_baseline_v1", "projected_margin_home", None)]
    # Prefer namespaced first-snapshot columns so each persisted V2
    # implementation is evaluated independently on its own eligible games.
    versioned_margin_columns = sorted(
        column for column in base.columns
        if column.startswith("v2model_") and column.endswith("_projected_margin_home")
    )
    if versioned_margin_columns:
        for margin_column in versioned_margin_columns:
            prefix = margin_column[:-len("projected_margin_home")]
            model_column = prefix + "model"
            label = (
                str(base[model_column].dropna().iloc[0])
                if model_column in base and base[model_column].notna().any()
                else prefix.removeprefix("v2model_").rstrip("_")
            )
            model_specs.append((f"V2:{label}", margin_column, None))
    elif "v2_projected_margin_home" in base.columns:
        # Backward compatibility for archives created before V2 version namespacing.
        if "v2_model" in base.columns:
            labels = base["v2_model"].fillna("UNVERSIONED").astype(str)
            for version in sorted(labels.unique()):
                model_specs.append((f"V2:{version}", "v2_projected_margin_home", labels.eq(version)))
        else:
            model_specs.append(("V2:experimental_interaction_v2", "v2_projected_margin_home", None))

    output = []
    for version, margin_column, version_mask in model_specs:
        subset = base.copy()
        if version_mask is not None:
            subset = subset.loc[version_mask].copy()
        if margin_column not in subset:
            continue
        subset[margin_column] = pd.to_numeric(subset[margin_column], errors="coerce")
        subset = subset.dropna(subset=[margin_column])
        subset = subset[subset[margin_column] != 0]
        subset = subset.drop_duplicates("game_id", keep="last")
        paired = subset[["game_id", "actual_margin_home", margin_column]].merge(
            market[["game_id", "favorite_won"]], on="game_id", how="inner", validate="one_to_one"
        )
        if paired.empty:
            continue
        model_correct = ((paired[margin_column] > 0) == (paired["actual_margin_home"] > 0))
        market_correct = paired["favorite_won"].astype(int).eq(1)
        n = len(paired)
        model_wins = int(model_correct.sum())
        market_wins = int(market_correct.sum())
        model_only = int((model_correct & ~market_correct).sum())
        market_only = int((~model_correct & market_correct).sum())
        model_accuracy = 100.0 * model_wins / n
        market_accuracy = 100.0 * market_wins / n

        # Paired uncertainty: each game's model-vs-market correctness difference
        # is resampled as a unit. This preserves the paired design.
        paired_delta = (model_correct.astype(int) - market_correct.astype(int)).tolist()
        delta_ci = _paired_bootstrap_mean_ci(paired_delta)
        ci_low_pp = (
            round(100.0 * delta_ci["ci_low"], 2)
            if delta_ci["ci_low"] is not None else None
        )
        ci_high_pp = (
            round(100.0 * delta_ci["ci_high"], 2)
            if delta_ci["ci_high"] is not None else None
        )

        # Exact two-sided McNemar/binomial test over discordant game outcomes.
        discordant = model_only + market_only
        if discordant == 0:
            mcnemar_p = 1.0
        else:
            tail = sum(math.comb(discordant, k) for k in range(min(model_only, market_only) + 1))
            mcnemar_p = min(1.0, 2.0 * tail / (2 ** discordant))

        output.append({
            "model_version": version,
            "paired_games": n,
            "model_wins": model_wins,
            "model_losses": n - model_wins,
            "model_accuracy_pct": round(model_accuracy, 2),
            "market_favorite_wins": market_wins,
            "market_favorite_losses": n - market_wins,
            "market_favorite_accuracy_pct": round(market_accuracy, 2),
            "model_minus_market_accuracy_pp": round(model_accuracy - market_accuracy, 2),
            "paired_accuracy_delta_ci95_low_pp": ci_low_pp,
            "paired_accuracy_delta_ci95_high_pp": ci_high_pp,
            "model_only_correct": model_only,
            "market_only_correct": market_only,
            "same_prediction": int((model_correct == market_correct).sum()),
            "mcnemar_exact_p_value": round(mcnemar_p, 6),
            "status": "PAIRED_EVALUATION_ONLY" if n >= 100 else "INSUFFICIENT_SAMPLE",
            "interpretation": "Paired accuracy only; CI and exact McNemar test quantify uncertainty; not ROI, CLV, or positive betting value",
        })
    return pd.DataFrame(output, columns=columns)



def build_identical_game_v1_v2_market_comparison(
    backtest_rows: pd.DataFrame,
    market_favorite_detail: pd.DataFrame,
    minimum_sample: int = 100,
    bootstrap_iterations: int = 3000,
    seed: int = 20261207,
) -> pd.DataFrame:
    """Compare V1, the primary four-factor V2, and market favorite on one exact cohort.

    Every reported accuracy and pairwise difference uses the same settled game IDs.
    This is a winner-direction diagnostic, not a betting ROI or probability-calibration
    result. The V2 margin column is explicitly versioned to prevent mixing experiments.
    """
    columns = [
        "comparison_cohort", "v1_model_version", "v2_model_version", "paired_games",
        "evaluation_dates", "date_block_ci_status", "uncertainty_method",
        "eligible_v1_v2_games", "market_favorite_games",
        "model_games_without_market", "market_games_without_models",
        "model_to_market_match_pct", "market_to_model_match_pct",
        "v1_wins", "v1_accuracy_pct", "v2_wins", "v2_accuracy_pct",
        "market_favorite_wins", "market_favorite_accuracy_pct",
        "v2_minus_v1_accuracy_pp", "v2_minus_v1_ci95_low_pp",
        "v2_minus_v1_ci95_high_pp", "v2_minus_v1_date_block_ci95_low_pp",
        "v2_minus_v1_date_block_ci95_high_pp", "v2_vs_v1_mcnemar_p",
        "v1_minus_market_accuracy_pp", "v1_minus_market_ci95_low_pp",
        "v1_minus_market_ci95_high_pp", "v1_minus_market_date_block_ci95_low_pp",
        "v1_minus_market_date_block_ci95_high_pp", "v1_vs_market_mcnemar_p",
        "v2_minus_market_accuracy_pp", "v2_minus_market_ci95_low_pp",
        "v2_minus_market_ci95_high_pp", "v2_minus_market_date_block_ci95_low_pp",
        "v2_minus_market_date_block_ci95_high_pp", "v2_vs_market_mcnemar_p",
        "status", "interpretation",
    ]
    empty = pd.DataFrame(columns=columns)
    if backtest_rows is None or market_favorite_detail is None:
        return empty
    if backtest_rows.empty or minimum_sample < 1:
        return empty

    v2_column = "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home"
    if v2_column not in backtest_rows.columns and "v2_projected_margin_home" in backtest_rows.columns:
        v2_column = "v2_projected_margin_home"
    required = {"game_id", "actual_margin_home", "projected_margin_home", v2_column}
    if not required.issubset(backtest_rows.columns):
        return empty
    if not {"game_id", "favorite_won"}.issubset(market_favorite_detail.columns):
        return empty

    base = backtest_rows.copy()
    parsed_dates = pd.Series(pd.NaT, index=base.index, dtype="datetime64[ns]")
    for date_col in ("date_result", "date_pred", "date"):
        if date_col in base:
            parsed_dates = parsed_dates.fillna(
                pd.to_datetime(base[date_col], format="mixed", errors="coerce")
            )
    base["_evaluation_date"] = parsed_dates.dt.strftime("%Y-%m-%d")
    base["game_id"] = base["game_id"].map(_game_key)
    for column in ("actual_margin_home", "projected_margin_home", v2_column):
        base[column] = pd.to_numeric(base[column], errors="coerce")
    base = base.dropna(subset=["game_id", "actual_margin_home", "projected_margin_home", v2_column])
    base = base[
        base["game_id"].ne("") & base["actual_margin_home"].ne(0)
        & base["projected_margin_home"].ne(0) & base[v2_column].ne(0)
    ].copy()
    base = base.drop_duplicates("game_id", keep="last")

    market = market_favorite_detail[["game_id", "favorite_won"]].copy()
    market["game_id"] = market["game_id"].map(_game_key)
    market["favorite_won"] = pd.to_numeric(market["favorite_won"], errors="coerce")
    market = market.dropna(subset=["game_id", "favorite_won"])
    market = market[
        market["game_id"].ne("") & market["favorite_won"].isin([0, 1])
    ].drop_duplicates("game_id", keep="last")
    model_game_ids = set(base["game_id"])
    market_game_ids = set(market["game_id"])
    paired = base[
        ["game_id", "actual_margin_home", "projected_margin_home", v2_column, "_evaluation_date"]
    ].merge(market, on="game_id", how="inner", validate="one_to_one")
    if paired.empty:
        v2_label = (
            "v2_four_factor_matchup_prior_v1_espn"
            if v2_column.startswith("v2model_v2_four_factor")
            else "v2_legacy_fallback"
        )
        return pd.DataFrame([{
            "comparison_cohort": "same_settled_games_with_pregame_v1_v2_and_market_favorite",
            "v1_model_version": "original_baseline_v1",
            "v2_model_version": v2_label,
            "paired_games": 0,
            "evaluation_dates": 0,
            "date_block_ci_status": "NO_PAIRED_GAMES",
            "uncertainty_method": "GAME_BOOTSTRAP_AND_DATE_BLOCK_BOOTSTRAP",
            "eligible_v1_v2_games": len(model_game_ids),
            "market_favorite_games": len(market_game_ids),
            "model_games_without_market": len(model_game_ids - market_game_ids),
            "market_games_without_models": len(market_game_ids - model_game_ids),
            "model_to_market_match_pct": 0.0 if model_game_ids else None,
            "market_to_model_match_pct": 0.0 if market_game_ids else None,
            "v1_wins": None, "v1_accuracy_pct": None,
            "v2_wins": None, "v2_accuracy_pct": None,
            "market_favorite_wins": None, "market_favorite_accuracy_pct": None,
            "v2_minus_v1_accuracy_pp": None, "v2_minus_v1_ci95_low_pp": None,
            "v2_minus_v1_ci95_high_pp": None,
            "v2_minus_v1_date_block_ci95_low_pp": None,
            "v2_minus_v1_date_block_ci95_high_pp": None,
            "v2_vs_v1_mcnemar_p": None,
            "v1_minus_market_accuracy_pp": None, "v1_minus_market_ci95_low_pp": None,
            "v1_minus_market_ci95_high_pp": None,
            "v1_minus_market_date_block_ci95_low_pp": None,
            "v1_minus_market_date_block_ci95_high_pp": None,
            "v1_vs_market_mcnemar_p": None,
            "v2_minus_market_accuracy_pp": None, "v2_minus_market_ci95_low_pp": None,
            "v2_minus_market_ci95_high_pp": None,
            "v2_minus_market_date_block_ci95_low_pp": None,
            "v2_minus_market_date_block_ci95_high_pp": None,
            "v2_vs_market_mcnemar_p": None,
            "status": "NO_IDENTICAL_GAMES",
            "interpretation": "No exact game IDs overlap between eligible V1/V2 projections and pregame market favorites.",
        }], columns=columns)

    actual = paired["actual_margin_home"] > 0
    v1_correct = (paired["projected_margin_home"] > 0).eq(actual)
    v2_correct = (paired[v2_column] > 0).eq(actual)
    market_correct = paired["favorite_won"].astype(int).eq(1)
    n = len(paired)

    def date_block_interval(delta_values, dates):
        if dates.isna().any():
            return None, None
        clusters = [
            group.astype(int).tolist()
            for _, group in pd.DataFrame({
                "_date": dates.astype(str).tolist(),
                "_delta": delta_values,
            }).groupby("_date", sort=True)["_delta"]
        ]
        if len(clusters) < 2 or bootstrap_iterations < 1:
            return None, None
        import random
        rng = random.Random(seed)
        estimates = []
        for _ in range(bootstrap_iterations):
            sampled = [clusters[rng.randrange(len(clusters))] for _ in clusters]
            flattened = [value for day in sampled for value in day]
            estimates.append(100 * sum(flattened) / len(flattened))
        estimates.sort()
        return (
            round(estimates[int(.025 * (len(estimates) - 1))], 2),
            round(estimates[int(.975 * (len(estimates) - 1))], 2),
        )

    def compare(left, right):
        delta = (left.astype(int) - right.astype(int)).tolist()
        ci = _paired_bootstrap_mean_ci(delta, iterations=bootstrap_iterations, seed=seed)
        date_ci = date_block_interval(delta, paired["_evaluation_date"])
        low = round(100 * ci["ci_low"], 2) if ci.get("ci_low") is not None else None
        high = round(100 * ci["ci_high"], 2) if ci.get("ci_high") is not None else None
        left_only = int((left & ~right).sum())
        right_only = int((~left & right).sum())
        discordant = left_only + right_only
        if discordant == 0:
            p_value = 1.0
        else:
            tail = sum(math.comb(discordant, k) for k in range(min(left_only, right_only) + 1))
            p_value = min(1.0, 2.0 * tail / (2 ** discordant))
        date_low, date_high = date_ci
        return round(100 * sum(delta) / n, 2), low, high, date_low, date_high, round(p_value, 6)

    v2_v1 = compare(v2_correct, v1_correct)
    v1_market = compare(v1_correct, market_correct)
    v2_market = compare(v2_correct, market_correct)
    v1_wins, v2_wins, market_wins = int(v1_correct.sum()), int(v2_correct.sum()), int(market_correct.sum())
    return pd.DataFrame([{
        "comparison_cohort": "same_settled_games_with_pregame_v1_v2_and_market_favorite",
        "v1_model_version": "original_baseline_v1",
        "v2_model_version": (
            "v2_four_factor_matchup_prior_v1_espn"
            if v2_column.startswith("v2model_v2_four_factor")
            else "v2_legacy_fallback"
        ),
        "paired_games": n,
        "evaluation_dates": int(paired["_evaluation_date"].nunique()),
        "date_block_ci_status": (
            "AVAILABLE" if paired["_evaluation_date"].notna().all()
            and paired["_evaluation_date"].nunique() >= 2
            else "MISSING_GAME_DATES" if paired["_evaluation_date"].isna().any()
            else "INSUFFICIENT_DATES"
        ),
        "uncertainty_method": "PAIRED_GAME_BOOTSTRAP_AND_PAIRED_TIP_DATE_BLOCK_BOOTSTRAP",
        "eligible_v1_v2_games": len(model_game_ids),
        "market_favorite_games": len(market_game_ids),
        "model_games_without_market": len(model_game_ids - market_game_ids),
        "market_games_without_models": len(market_game_ids - model_game_ids),
        "model_to_market_match_pct": round(100 * n / len(model_game_ids), 2) if model_game_ids else None,
        "market_to_model_match_pct": round(100 * n / len(market_game_ids), 2) if market_game_ids else None,
        "v1_wins": v1_wins,
        "v1_accuracy_pct": round(100 * v1_wins / n, 2),
        "v2_wins": v2_wins,
        "v2_accuracy_pct": round(100 * v2_wins / n, 2),
        "market_favorite_wins": market_wins,
        "market_favorite_accuracy_pct": round(100 * market_wins / n, 2),
        "v2_minus_v1_accuracy_pp": v2_v1[0],
        "v2_minus_v1_ci95_low_pp": v2_v1[1],
        "v2_minus_v1_ci95_high_pp": v2_v1[2],
        "v2_minus_v1_date_block_ci95_low_pp": v2_v1[3],
        "v2_minus_v1_date_block_ci95_high_pp": v2_v1[4],
        "v2_vs_v1_mcnemar_p": v2_v1[5],
        "v1_minus_market_accuracy_pp": v1_market[0],
        "v1_minus_market_ci95_low_pp": v1_market[1],
        "v1_minus_market_ci95_high_pp": v1_market[2],
        "v1_minus_market_date_block_ci95_low_pp": v1_market[3],
        "v1_minus_market_date_block_ci95_high_pp": v1_market[4],
        "v1_vs_market_mcnemar_p": v1_market[5],
        "v2_minus_market_accuracy_pp": v2_market[0],
        "v2_minus_market_ci95_low_pp": v2_market[1],
        "v2_minus_market_ci95_high_pp": v2_market[2],
        "v2_minus_market_date_block_ci95_low_pp": v2_market[3],
        "v2_minus_market_date_block_ci95_high_pp": v2_market[4],
        "v2_vs_market_mcnemar_p": v2_market[5],
        "status": "PAIRED_EVALUATION_ONLY" if n >= minimum_sample else "INSUFFICIENT_SAMPLE",
        "interpretation": (
            "V1, primary four-factor V2, and market favorite are scored on the exact same settled games; "
            "paired bootstrap intervals and exact McNemar tests quantify uncertainty; not ROI or betting value"
        ),
    }], columns=columns)


def build_chronological_winner_confidence_bands(
    rows: pd.DataFrame, minimum_sample: int = 30,
    bootstrap_iterations: int = 2000, seed: int = 20261207,
) -> pd.DataFrame:
    """Score chronological winner-confidence bands using each model's own pre-tip timestamp.

    Rows are ordered by scheduled tip time, not by file order. A model's
    projection is eligible only when its own persisted timestamp is strictly
    earlier than tip. This is an evaluation diagnostic, not calibration or ROI.
    """
    columns = [
        "model_version", "period_type", "period", "confidence_band", "games",
        "wins", "losses", "winner_accuracy_pct", "wilson_95_low_pct",
        "wilson_95_high_pct", "date_block_95_low_pct", "date_block_95_high_pct",
        "evaluation_dates", "date_block_ci_status", "uncertainty_method",
        "coverage_pct", "status", "confidence_basis",
        "projection_timestamp_column", "timestamp_excluded_rows",
        "period_first_tip_utc", "period_last_tip_utc",
    ]
    if rows is None or rows.empty or minimum_sample < 1:
        return pd.DataFrame(columns=columns)
    date_col = next((c for c in ("date_result", "date_pred", "date") if c in rows), None)
    tip_col = next((c for c in ("tip_time_result", "tip_time_pred", "tip_time") if c in rows), None)
    if date_col is None or tip_col is None or "actual_margin_home" not in rows:
        return pd.DataFrame(columns=columns)

    frame = rows.copy()
    frame["_tip_utc"] = pd.to_datetime(
        [_pregame_tip_utc(d, t) for d, t in zip(frame[date_col], frame[tip_col])],
        errors="coerce", utc=True,
    )
    frame["_tip_date"] = (
        frame["_tip_utc"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    frame["_actual"] = pd.to_numeric(frame["actual_margin_home"], errors="coerce")
    frame = frame.dropna(subset=["_tip_utc", "_tip_date", "_actual"])
    frame = frame[frame["_actual"] != 0].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)

    model_specs = [("original_baseline_v1", "projected_margin_home", "projected_at_utc")]
    namespaced = sorted(
        c for c in frame.columns
        if c.startswith("v2model_") and c.endswith("_projected_margin_home")
    )
    if namespaced:
        for margin_column in namespaced:
            prefix = margin_column[:-len("projected_margin_home")]
            model_column = prefix + "model"
            timestamp_column = prefix + "projected_at_utc"
            label = (
                str(frame[model_column].dropna().iloc[0])
                if model_column in frame and frame[model_column].notna().any()
                else prefix.removeprefix("v2model_").rstrip("_")
            )
            model_specs.append((f"V2:{label}", margin_column, timestamp_column))
    elif "v2_projected_margin_home" in frame:
        label = (
            str(frame["v2_model"].dropna().iloc[0])
            if "v2_model" in frame and frame["v2_model"].notna().any()
            else "experimental_v2_unversioned"
        )
        model_specs.append((f"V2:{label}", "v2_projected_margin_home", "v2_projected_at_utc"))

    output = []
    import random
    rng = random.Random(seed)

    def date_block_interval(band_rows):
        date_groups = [
            values.astype(int).tolist()
            for _, values in band_rows.groupby("_tip_date", sort=True)["_correct"]
        ]
        if len(date_groups) < 2 or bootstrap_iterations < 1:
            return None, None, len(date_groups)
        estimates = []
        for _ in range(bootstrap_iterations):
            sampled = [date_groups[rng.randrange(len(date_groups))] for _ in date_groups]
            flattened = [value for day in sampled for value in day]
            estimates.append(100 * sum(flattened) / len(flattened))
        estimates.sort()
        low = estimates[int(.025 * (len(estimates) - 1))]
        high = estimates[int(.975 * (len(estimates) - 1))]
        return round(low, 2), round(high, 2), len(date_groups)

    def append_group(model, period_type, period, group, denominator,
                     timestamp_column, excluded_rows):
        for band, band_rows in group.groupby("_band", observed=True, sort=True):
            n = len(band_rows)
            wins = int(band_rows["_correct"].sum())
            p = wins / n
            block_low, block_high, evaluation_dates = date_block_interval(band_rows)
            z = 1.959963984540054
            denom = 1 + z * z / n
            center = (p + z * z / (2 * n)) / denom
            half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
            output.append({
                "model_version": model,
                "period_type": period_type,
                "period": period,
                "confidence_band": str(band),
                "games": n,
                "wins": wins,
                "losses": n - wins,
                "winner_accuracy_pct": round(100 * p, 2),
                "wilson_95_low_pct": round(100 * max(0, center - half), 2),
                "wilson_95_high_pct": round(100 * min(1, center + half), 2),
                "date_block_95_low_pct": block_low,
                "date_block_95_high_pct": block_high,
                "evaluation_dates": evaluation_dates,
                "date_block_ci_status": (
                    "AVAILABLE" if block_low is not None else "INSUFFICIENT_DATES"
                ),
                "uncertainty_method": "DATE_BLOCK_BOOTSTRAP; Wilson interval retained as binomial reference",
                "coverage_pct": round(100 * n / denominator, 2) if denominator else None,
                "status": "REVIEW_ONLY" if n >= minimum_sample else "INSUFFICIENT_SAMPLE",
                "confidence_basis": (
                    "model_specific_projection_timestamp_strictly_before_tip; "
                    "chronological_tip_order; Wilson_95_interval"
                ),
                "projection_timestamp_column": timestamp_column,
                "timestamp_excluded_rows": excluded_rows,
                "period_first_tip_utc": group["_tip_utc"].min().isoformat(),
                "period_last_tip_utc": group["_tip_utc"].max().isoformat(),
            })

    for model, margin_column, timestamp_column in model_specs:
        if margin_column not in frame or timestamp_column not in frame:
            continue
        model_rows = frame.copy()
        model_rows["_margin"] = pd.to_numeric(model_rows[margin_column], errors="coerce")
        model_rows["_projection_utc"] = pd.to_datetime(
            model_rows[timestamp_column], format="mixed", utc=True, errors="coerce"
        )
        before_filter = len(model_rows)
        eligible = (
            model_rows["_margin"].notna()
            & model_rows["_projection_utc"].notna()
            & model_rows["_projection_utc"].lt(model_rows["_tip_utc"])
        )
        model_rows = model_rows.loc[eligible].copy()
        excluded_rows = int(before_filter - len(model_rows))
        if model_rows.empty:
            continue
        model_rows = model_rows[
            (model_rows["_margin"] != 0) & (model_rows["_actual"] != 0)
        ].copy()
        if model_rows.empty:
            continue
        model_rows["_month"] = model_rows["_tip_utc"].dt.strftime("%Y-%m")
        model_rows["_band"] = pd.cut(
            model_rows["_margin"].abs(),
            bins=[-0.001, 3, 5, 7, 10, float("inf")],
            labels=["0-3", "3-5", "5-7", "7-10", "10+"],
            right=False,
        ).astype("string")
        model_rows["_correct"] = (
            ((model_rows["_margin"] > 0) == (model_rows["_actual"] > 0))
        ).astype(int)
        model_rows = model_rows.sort_values(
            ["_tip_utc", "_projection_utc", "game_id"]
            if "game_id" in model_rows else ["_tip_utc", "_projection_utc"],
            kind="stable",
        )
        months = sorted(model_rows["_month"].unique())
        for month in months:
            group = model_rows[model_rows["_month"] == month]
            append_group(model, "monthly", month, group, len(group),
                         timestamp_column, excluded_rows)
        for month in months:
            expanding = model_rows[model_rows["_month"] <= month]
            append_group(model, "expanding_to_date", month, expanding, len(expanding),
                         timestamp_column, excluded_rows)
    return pd.DataFrame(output, columns=columns)


def build_bet_selection_backtest(
    market_history_path: Path,
    settled_results: pd.DataFrame,
    top_n_values=(5, 10, 20),
    probability_thresholds=(0.70, 0.75, 0.80),
    minimum_bets: int = 100,
    minimum_dates: int = 10,
    max_quote_age_minutes: int = 60,
    bootstrap_iterations: int = 2000,
    seed: int = 20261207,
):
    """Evaluate fixed selection rules in independent market and price cohorts.

    Uses only the latest pre-tip quote per book, chooses the most widely quoted
    exact line for each model/game/market/side, then the best executable decimal
    price among books at that line. It reports an all-market pool, separate
    market pools, and separate market/price-band pools. One selection per game
    is enforced within each pool, so different markets can be evaluated without
    letting multiple same-market sides inflate a cohort.

    This evaluates recorded market-history coverage, not guaranteed bet
    availability. First-half markets are excluded because the settled archive
    has no verified half-time scores.
    """
    summary_columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "selection_rule", "rule_value", "evaluation_dates", "eligible_game_days",
        "bets", "wins", "losses", "pushes", "win_rate_pct",
        "wilson_95_low_pct", "wilson_95_high_pct", "date_block_95_low_pct",
        "date_block_95_high_pct", "date_block_ci_status", "uncertainty_method",
        "net_units", "roi_pct", "average_decimal_odds",
        "minimum_bets_for_interpretation", "minimum_dates_for_interpretation",
        "status", "price_basis", "max_quote_age_minutes", "one_bet_per_game",
    ]
    detail_columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "selection_rule", "rule_value", "date", "game_id", "matchup",
        "market", "side", "line", "selection", "model_probability",
        "best_decimal_odds", "best_book", "books_at_line", "raw_ev_per_unit",
        "outcome", "net_units", "snapshot_at", "quote_age_minutes", "price_band",
    ]
    empty_summary = pd.DataFrame(columns=summary_columns)
    empty_detail = pd.DataFrame(columns=detail_columns)
    if not market_history_path.exists() or settled_results is None or settled_results.empty:
        return empty_summary, empty_detail
    try:
        market = pd.read_csv(market_history_path)
    except Exception:
        return empty_summary, empty_detail
    required_market = {
        "game_id", "date", "home_team", "away_team", "book", "period",
        "market", "captured_at", "side", "line", "odds", "odds_format",
        "model_probability", "model_version",
    }
    required_results = {"game_id", "home_score", "away_score"}
    if market.empty or not required_market.issubset(market.columns) or not required_results.issubset(settled_results.columns):
        return empty_summary, empty_detail

    results = settled_results.copy()
    results["home_score"] = pd.to_numeric(results["home_score"], errors="coerce")
    results["away_score"] = pd.to_numeric(results["away_score"], errors="coerce")
    results = results.dropna(subset=["home_score", "away_score"])
    results = results[(results["home_score"] > 0) & (results["away_score"] > 0)].copy()
    date_col = next((c for c in ("date_result", "date_pred", "date") if c in results), None)
    home_col = next((c for c in ("home_team_result", "home_team_pred", "home_team") if c in results), None)
    away_col = next((c for c in ("away_team_result", "away_team_pred", "away_team") if c in results), None)
    if date_col is None or home_col is None or away_col is None:
        return empty_summary, empty_detail
    results["_date_key"] = pd.to_datetime(results[date_col], errors="coerce").dt.strftime("%Y-%m-%d")
    results["_home_key"] = results[home_col].map(_norm_team)
    results["_away_key"] = results[away_col].map(_norm_team)
    results["_id_key"] = results["game_id"].map(_game_key)
    # A present game_id column is not sufficient: blank IDs share one deduplication
    # key and can collapse unrelated settled games. Exclude them before fallback.
    results = results[
        results["_date_key"].notna()
        & results["_id_key"].astype(str).str.strip().ne("")
    ].copy()
    if results.empty:
        return empty_summary, empty_detail
    results = results.drop_duplicates("_id_key", keep="last")
    by_id = {row["_id_key"]: row for _, row in results.iterrows()}
    by_event = {}
    for _, row in results.iterrows():
        event = (row["_date_key"], tuple(sorted([row["_home_key"], row["_away_key"]])))
        by_event.setdefault(event, []).append(row)
    market["_game_start_utc"] = pd.to_datetime(market["date"], format="mixed", utc=True, errors="coerce")
    market["_captured_utc"] = pd.to_datetime(market["captured_at"], format="mixed", utc=True, errors="coerce")
    market = market.dropna(subset=["_game_start_utc", "_captured_utc"]).copy()
    market = market[market["_captured_utc"] < market["_game_start_utc"]].copy()
    market["_quote_age_minutes"] = (
        market["_game_start_utc"] - market["_captured_utc"]
    ).dt.total_seconds() / 60.0
    market = market[market["_quote_age_minutes"] <= max(1, int(max_quote_age_minutes))].copy()
    market = market[market["period"].astype(str).str.lower().eq("ft")].copy()
    market["_local_date"] = market["_game_start_utc"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    market["_id_key"] = market["game_id"].map(_game_key)
    # Do not use team/date fallback to rescue quotes without their own stable ID.
    market = market[market["_id_key"].astype(str).str.strip().ne("")].copy()
    if market.empty:
        return empty_summary, empty_detail
    market["_home_key"] = market["home_team"].map(_norm_team)
    market["_away_key"] = market["away_team"].map(_norm_team)

    joined_rows = []
    for _, quote in market.iterrows():
        result = by_id.get(quote["_id_key"])
        if result is None:
            event = (quote["_local_date"], tuple(sorted([quote["_home_key"], quote["_away_key"]])))
            matches = by_event.get(event, [])
            if len(matches) != 1:
                continue
            result = matches[0]
        same_order = (
            quote["_home_key"] == result["_home_key"]
            and quote["_away_key"] == result["_away_key"]
        )
        reverse_order = (
            quote["_home_key"] == result["_away_key"]
            and quote["_away_key"] == result["_home_key"]
        )
        if not (same_order or reverse_order):
            continue
        row_home_score = float(result["home_score"] if same_order else result["away_score"])
        row_away_score = float(result["away_score"] if same_order else result["home_score"])
        market_name = str(quote["market"]).strip().lower()
        side = str(quote["side"]).strip().lower()
        line = pd.to_numeric(pd.Series([quote.get("selection_line", quote.get("line"))]), errors="coerce").iloc[0]
        if pd.isna(line) and market_name != "moneyline":
            line = pd.to_numeric(pd.Series([quote.get("line")]), errors="coerce").iloc[0]
        probability = pd.to_numeric(pd.Series([quote["model_probability"]]), errors="coerce").iloc[0]
        odds = pd.to_numeric(pd.Series([quote["odds"]]), errors="coerce").iloc[0]
        if pd.isna(probability) or not 0 < float(probability) < 1 or pd.isna(odds) or float(odds) <= 1:
            continue
        if str(quote["odds_format"]).lower() != "decimal":
            continue
        margin = row_home_score - row_away_score
        total = row_home_score + row_away_score
        if market_name == "moneyline":
            difference = margin if side == "home" else -margin if side == "away" else None
        elif market_name == "spread" and pd.notna(line):
            difference = (margin if side == "home" else -margin if side == "away" else None)
            if difference is not None:
                difference += float(line)
        elif market_name == "total" and pd.notna(line):
            difference = (total - float(line)) if side == "over" else (float(line) - total) if side == "under" else None
        elif market_name in ("team_total_home", "team_total_away") and pd.notna(line):
            team_score = row_home_score if market_name == "team_total_home" else row_away_score
            difference = (team_score - float(line)) if side == "over" else (float(line) - team_score) if side == "under" else None
        else:
            continue
        if difference is None:
            continue
        outcome = None if abs(difference) < 1e-9 else 1 if difference > 0 else 0
        joined_rows.append({
            "model_version": str(quote["model_version"]),
            "date": quote["_local_date"],
            "game_id": quote["_id_key"],
            "matchup": f"{quote['away_team']} @ {quote['home_team']}",
            "market": market_name, "side": side, "line": None if pd.isna(line) else float(line),
            "selection": str(quote.get("selection") or f"{side} {market_name}"),
            "model_probability": float(probability), "odds": float(odds),
            "book": str(quote["book"]), "captured_at": quote["_captured_utc"],
            "outcome": outcome,
            "quote_age_minutes": float(quote["_quote_age_minutes"]),
        })
    if not joined_rows:
        return empty_summary, empty_detail
    quotes = pd.DataFrame(joined_rows)
    quotes["_line_key"] = quotes["line"].map(lambda x: "ML" if pd.isna(x) else f"{float(x):.4f}")
    # Latest pre-tip quote from each book for each exact selection/line.
    quotes = quotes.sort_values("captured_at", kind="stable").drop_duplicates(
        ["model_version", "game_id", "market", "side", "_line_key", "book"], keep="last"
    )
    # Choose the most widely quoted line; ties go to the line closest to the
    # median of available lines. For that line, use median model probability
    # and the best available book price.
    candidate_rows = []
    group_keys = ["model_version", "game_id", "market", "side"]
    for key, group in quotes.groupby(group_keys, dropna=False, sort=False):
        counts = group.groupby("_line_key")["book"].nunique()
        max_books = int(counts.max())
        line_keys = list(counts[counts == max_books].index)
        numeric_lines = group[group["_line_key"] != "ML"]["line"].dropna()
        median_line = float(numeric_lines.median()) if not numeric_lines.empty else None
        if median_line is None:
            selected_key = "ML"
        else:
            selected_key = min(
                line_keys,
                key=lambda item: (abs(float(item) - median_line) if item != "ML" else float("inf"), item),
            )
        selected = group[group["_line_key"] == selected_key].copy()
        best_idx = selected["odds"].astype(float).idxmax()
        best = selected.loc[best_idx]
        probability = float(selected["model_probability"].median())
        odds = float(best["odds"])
        outcome = best["outcome"]
        candidate_rows.append({
            "model_version": key[0], "game_id": key[1], "date": best["date"],
            "matchup": best["matchup"], "market": key[2], "side": key[3],
            "line": best["line"], "selection": best["selection"],
            "model_probability": probability, "best_decimal_odds": odds,
            "best_book": best["book"], "books_at_line": int(selected["book"].nunique()),
            "raw_ev_per_unit": probability * (odds - 1.0) - (1.0 - probability),
            "outcome": outcome, "snapshot_at": best["captured_at"].isoformat(),
            "quote_age_minutes": float(best["quote_age_minutes"]),
        })
    candidates = pd.DataFrame(candidate_rows)
    # Extreme-priced moneylines remain valid winner observations but are not
    # treated as useful straight-bet candidates in this selection experiment.
    candidates = candidates[
        candidates["market"].isin(["moneyline", "spread", "total", "team_total_home", "team_total_away"])
        & ~((candidates["market"] == "moneyline") & (candidates["best_decimal_odds"] < 1.10))
    ].copy()
    if candidates.empty:
        return empty_summary, empty_detail

    price_edges = [-float("inf"), 1.10, 1.25, 1.50, 1.75, 2.00, 2.50, float("inf")]
    price_labels = ["<1.10", "1.10-1.24", "1.25-1.49", "1.50-1.74",
                    "1.75-1.99", "2.00-2.49", "2.50+"]
    candidates["price_band"] = pd.cut(
        candidates["best_decimal_odds"], bins=price_edges, labels=price_labels,
        right=False, include_lowest=True,
    ).astype(str)

    # Keep separate candidate pools. Each pool enforces one selection per game,
    # but a game can be evaluated independently in its spread, total, and price
    # cohorts instead of being assigned to only its single highest-probability
    # market across the entire slate.
    candidate_pools = []
    def add_candidate_pool(frame, selection_scope, market_scope, price_scope):
        if frame.empty:
            return
        pool = frame.sort_values(
            ["model_version", "date", "model_probability", "raw_ev_per_unit"],
            ascending=[True, True, False, False], kind="stable",
        ).drop_duplicates(["model_version", "date", "game_id"], keep="first").copy()
        if pool.empty:
            return
        pool["selection_scope"] = selection_scope
        pool["market_scope"] = market_scope
        pool["price_scope"] = price_scope
        candidate_pools.append(pool)

    add_candidate_pool(candidates, "ALL_MARKETS", "ALL", "ALL")
    for market_name in sorted(candidates["market"].unique()):
        market_candidates = candidates[candidates["market"] == market_name]
        add_candidate_pool(market_candidates, "MARKET", market_name, "ALL")
        for price_label in price_labels:
            price_candidates = market_candidates[market_candidates["price_band"] == price_label]
            add_candidate_pool(price_candidates, "MARKET_PRICE_BAND", market_name, price_label)
    if not candidate_pools:
        return empty_summary, empty_detail
    candidates = pd.concat(candidate_pools, ignore_index=True)

    detail_rows, summary_rows = [], []
    import random
    rng = random.Random(seed)

    def date_block_interval(selected_rows):
        # Resample complete slate dates, not individual wagers, so correlated
        # outcomes within a day's slate do not masquerade as independent bets.
        blocks = []
        for _, day in selected_rows.groupby("date", sort=True):
            wins_day = int((day["outcome"] == 1).sum())
            decided_day = int(day["outcome"].isin([0, 1]).sum())
            # Keep push-only dates as blocks: they contribute no decided-bet
            # denominator, but still determine whether the sample spans one or
            # multiple independent slate dates.
            blocks.append((wins_day, decided_day))
        if len(blocks) < 2 or bootstrap_iterations < 1:
            return None, None, len(blocks)
        estimates = []
        for _ in range(int(bootstrap_iterations)):
            sampled = [blocks[rng.randrange(len(blocks))] for _ in blocks]
            wins_sample = sum(item[0] for item in sampled)
            decided_sample = sum(item[1] for item in sampled)
            if decided_sample:
                estimates.append(100.0 * wins_sample / decided_sample)
        if not estimates:
            return None, None, len(blocks)
        estimates.sort()
        low = estimates[int(.025 * (len(estimates) - 1))]
        high = estimates[int(.975 * (len(estimates) - 1))]
        return round(low, 2), round(high, 2), len(blocks)

    rules = [("top_n", int(n)) for n in top_n_values] + [
        ("minimum_probability", float(p)) for p in probability_thresholds
    ]
    pool_keys = ["model_version", "selection_scope", "market_scope", "price_scope"]
    for pool_key, model_group in candidates.groupby(pool_keys, sort=True, dropna=False):
        model_version, selection_scope, market_scope, price_scope = pool_key
        for rule, value in rules:
            if rule == "top_n":
                selected = model_group.groupby("date", sort=True, group_keys=False).head(int(value)).copy()
            else:
                selected = model_group[model_group["model_probability"] >= float(value)].copy()
            if selected.empty:
                continue
            selected["selection_rule"] = rule
            selected["rule_value"] = value
            selected["net_units"] = selected.apply(
                lambda row: float(row["best_decimal_odds"] - 1.0) if row["outcome"] == 1
                else -1.0 if row["outcome"] == 0 else 0.0, axis=1
            )
            detail_rows.extend(selected.to_dict("records"))
            wins = int((selected["outcome"] == 1).sum())
            losses = int((selected["outcome"] == 0).sum())
            pushes = int(selected["outcome"].isna().sum())
            bets = wins + losses + pushes
            decided = wins + losses
            dates = int(selected["date"].nunique())
            p_hat = wins / decided if decided else None
            if decided:
                z = 1.959963984540054
                denom = 1 + z * z / decided
                center = (p_hat + z * z / (2 * decided)) / denom
                radius = z * ((p_hat * (1 - p_hat) / decided + z * z / (4 * decided * decided)) ** 0.5) / denom
                ci_low, ci_high = 100 * (center - radius), 100 * (center + radius)
            else:
                ci_low = ci_high = None
            net_units = float(selected["net_units"].sum())
            block_low, block_high, block_dates = date_block_interval(selected)
            block_status = (
                "AVAILABLE" if block_low is not None
                else "SINGLE_DATE" if block_dates == 1
                else "UNAVAILABLE"
            )
            summary_rows.append({
                "model_version": model_version, "selection_scope": selection_scope,
                "market_scope": market_scope, "price_scope": price_scope,
                "selection_rule": rule, "rule_value": value,
                "evaluation_dates": dates, "eligible_game_days": int(model_group["date"].nunique()),
                "bets": bets, "wins": wins, "losses": losses, "pushes": pushes,
                "win_rate_pct": round(100 * p_hat, 2) if p_hat is not None else None,
                "wilson_95_low_pct": round(ci_low, 2) if ci_low is not None else None,
                "wilson_95_high_pct": round(ci_high, 2) if ci_high is not None else None,
                "date_block_95_low_pct": block_low,
                "date_block_95_high_pct": block_high,
                "date_block_ci_status": block_status,
                "uncertainty_method": "DATE_BLOCK_BOOTSTRAP; Wilson interval retained as binomial reference",
                "net_units": round(net_units, 3),
                "roi_pct": round(100 * net_units / bets, 2) if bets else None,
                "average_decimal_odds": round(float(selected["best_decimal_odds"].mean()), 4),
                "minimum_bets_for_interpretation": int(minimum_bets),
                "minimum_dates_for_interpretation": int(minimum_dates),
                "status": "INSUFFICIENT_SAMPLE" if bets < minimum_bets or dates < minimum_dates else "EVALUATION_ONLY",
                "price_basis": "LATEST_PRETIP_PER_BOOK_WITHIN_FRESHNESS_WINDOW; MOST_WIDELY_QUOTED_LINE; BEST_DECIMAL_ODDS",
                "max_quote_age_minutes": int(max_quote_age_minutes),
                "one_bet_per_game": True,
            })
    summary = pd.DataFrame(summary_rows, columns=summary_columns)
    detail = pd.DataFrame(detail_rows, columns=detail_columns)
    return summary, detail




def build_torvik_archive_settled_results(torvik_archive_rows):
    """Convert settled Torvik archive margins/totals into result rows for matching audits."""
    required = {
        "game_id", "date", "home_team", "away_team",
        "actual_margin_home", "actual_total",
    }
    output_columns = [
        "game_id", "date", "home_team", "away_team", "home_score", "away_score",
    ]
    if not isinstance(torvik_archive_rows, pd.DataFrame) or torvik_archive_rows.empty:
        return pd.DataFrame(columns=output_columns)
    if not required.issubset(torvik_archive_rows.columns):
        return pd.DataFrame(columns=output_columns)
    results = torvik_archive_rows.copy()
    results["actual_margin_home"] = pd.to_numeric(
        results["actual_margin_home"], errors="coerce"
    )
    results["actual_total"] = pd.to_numeric(results["actual_total"], errors="coerce")
    results = results.dropna(
        subset=["game_id", "date", "home_team", "away_team",
                "actual_margin_home", "actual_total"]
    ).copy()
    results["home_score"] = (
        results["actual_total"] + results["actual_margin_home"]
    ) / 2
    results["away_score"] = (
        results["actual_total"] - results["actual_margin_home"]
    ) / 2
    return results[output_columns].reset_index(drop=True)


def build_market_result_match_audit(
    market_history_path: Path,
    settled_results: pd.DataFrame,
):
    """Audit archived market snapshots against settled results before selection.

    Uses historical_snapshot_at for historical archive rows, observed_at for
    live archive observations, and captured_at only as a final fallback. The
    audit counts stable-ID matches, unique date/team fallback matches,
    ambiguous fallbacks, unmatched quote games, and settled games without any
    pre-tip quote in each period/market cohort. It does not impose the
    60-minute selection freshness rule: this is archive coverage, not bet
    eligibility.
    """
    columns = [
        "period", "market", "quote_games", "matched_by_game_id",
        "matched_by_event_fallback", "game_id_team_mismatch",
        "ambiguous_event_fallback", "unmatched_quote_games", "settled_games",
        "settled_games_with_quote", "settled_games_without_quote",
        "settled_results_missing_game_id", "match_rate_pct",
        "historical_snapshot_rows", "live_observation_rows",
        "invalid_historical_timestamp_rows", "status",
    ]
    empty = pd.DataFrame(columns=columns)
    if not market_history_path.exists() or settled_results is None or settled_results.empty:
        return empty
    try:
        quotes = pd.read_csv(market_history_path, dtype={"game_id": "string"})
    except Exception:
        return empty
    required_q = {"game_id", "date", "home_team", "away_team", "period", "market"}
    required_r = {"game_id", "home_score", "away_score"}
    if quotes.empty or not required_q.issubset(quotes.columns) or not required_r.issubset(settled_results.columns):
        return empty
    results = settled_results.copy()
    date_col = next((col for col in ("date_result", "date_pred", "date") if col in results), None)
    home_col = next((col for col in ("home_team_result", "home_team_pred", "home_team") if col in results), None)
    away_col = next((col for col in ("away_team_result", "away_team_pred", "away_team") if col in results), None)
    if not all((date_col, home_col, away_col)):
        return empty
    results["home_score"] = pd.to_numeric(results["home_score"], errors="coerce")
    results["away_score"] = pd.to_numeric(results["away_score"], errors="coerce")
    results = results.dropna(subset=["home_score", "away_score"]).copy()
    results = results[(results["home_score"] > 0) & (results["away_score"] > 0)].copy()
    results["_id"] = results["game_id"].map(_game_key)
    results["_date"] = pd.to_datetime(results[date_col], errors="coerce").dt.strftime("%Y-%m-%d")
    results["_home"] = results[home_col].map(_norm_team)
    results["_away"] = results[away_col].map(_norm_team)
    results = results[
        results["_date"].notna() & results["_home"].ne("") & results["_away"].ne("")
    ].copy()
    valid_result_ids = results["_id"].astype(str).str.strip().ne("")
    results_with_ids = results[valid_result_ids].drop_duplicates("_id", keep="last")
    results_without_ids = results[~valid_result_ids]
    results = pd.concat([results_with_ids, results_without_ids], ignore_index=True)
    results["_event"] = results.apply(
        lambda row: (row["_date"], tuple(sorted([row["_home"], row["_away"]]))), axis=1
    )
    by_id = set(results["_id"])
    by_event = {}
    for _, row in results.iterrows():
        by_event.setdefault(row["_event"], []).append(row["_id"])

    quotes = quotes.copy()
    quotes["_id"] = quotes["game_id"].map(_game_key)
    quotes["_tip"] = pd.to_datetime(quotes["date"], format="mixed", utc=True, errors="coerce")
    quote_local_dates = (
        quotes["_tip"].dropna().dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    if not quote_local_dates.empty:
        quote_ids = set(quotes["_id"].dropna().astype(str).str.strip())
        quote_ids.discard("")
        in_window = results[
            results["_date"].between(quote_local_dates.min(), quote_local_dates.max())
        ]
        # Retain any settled result explicitly referenced by a stable quote ID,
        # even if provider and result feeds place the same game on adjacent
        # calendar dates. Other results remain restricted to the archive window.
        id_referenced = results[results["_id"].astype(str).isin(quote_ids)]
        results = pd.concat([in_window, id_referenced], ignore_index=True).drop_duplicates(
            subset=["_id", "_event"], keep="last"
        )
        by_id = set(results["_id"])
        by_event = {}
        for _, result_row in results.iterrows():
            by_event.setdefault(result_row["_event"], []).append(result_row["_id"])
    historical = pd.to_datetime(
        quotes["historical_snapshot_at"] if "historical_snapshot_at" in quotes
        else pd.Series(pd.NA, index=quotes.index),
        format="mixed", utc=True, errors="coerce",
    )
    observed = pd.to_datetime(
        quotes["observed_at"] if "observed_at" in quotes
        else pd.Series(pd.NA, index=quotes.index),
        format="mixed", utc=True, errors="coerce",
    )
    provider = pd.to_datetime(
        quotes["captured_at"] if "captured_at" in quotes
        else pd.Series(pd.NA, index=quotes.index),
        format="mixed", utc=True, errors="coerce",
    )
    quotes["_capture"] = historical.where(historical.notna(), observed.where(observed.notna(), provider))
    quotes["period"] = quotes["period"].astype(str).str.lower().str.strip()
    quotes["market"] = quotes["market"].astype(str).str.lower().str.strip()
    quotes["_invalid_historical_timestamp"] = historical.notna() & provider.notna() & provider.gt(historical)
    invalid_historical_counts = quotes[quotes["_invalid_historical_timestamp"]].groupby(
        ["period", "market"], dropna=False
    ).size().to_dict()
    quotes["_timestamp_basis"] = "CAPTURED_AT_FALLBACK"
    quotes.loc[observed.notna() & historical.isna(), "_timestamp_basis"] = "LIVE_OBSERVED_AT"
    quotes.loc[historical.notna(), "_timestamp_basis"] = "HISTORICAL_SNAPSHOT_AT"
    quotes = quotes[
        quotes["_tip"].notna() & quotes["_capture"].notna()
        & quotes["_capture"].lt(quotes["_tip"])
        & ~quotes["_invalid_historical_timestamp"]
    ].copy()
    if quotes.empty:
        settled_events = set(results["_event"])
        return pd.DataFrame([
            {
                "period": period, "market": market, "quote_games": 0,
                "matched_by_game_id": 0, "matched_by_event_fallback": 0,
                "game_id_team_mismatch": 0, "ambiguous_event_fallback": 0,
                "unmatched_quote_games": 0,
                "settled_games": len(settled_events), "settled_games_with_quote": 0,
                "settled_games_without_quote": len(settled_events),
                "settled_results_missing_game_id": int(
                    results.loc[results["_id"].astype(str).str.strip().eq(""), "_event"].nunique()
                ),
                "match_rate_pct": None,
                "historical_snapshot_rows": 0, "live_observation_rows": 0,
                "invalid_historical_timestamp_rows": int(count),
                "status": "MATCH_REVIEW_REQUIRED",
            }
            for (period, market), count in sorted(invalid_historical_counts.items())
        ], columns=columns) if invalid_historical_counts else empty
    quotes["_home"] = quotes["home_team"].map(_norm_team)
    quotes["_away"] = quotes["away_team"].map(_norm_team)
    quotes["_date"] = quotes["_tip"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    quotes["_event"] = quotes.apply(
        lambda row: (row["_date"], tuple(sorted([row["_home"], row["_away"]]))), axis=1
    )
    quotes["_quote_key"] = quotes.apply(
        lambda row: (
            f"id:{row['_id']}" if str(row["_id"]).strip()
            else f"event:{row['_event'][0]}:{row['_event'][1][0]}:{row['_event'][1][1]}"
        ), axis=1,
    )
    results_with_ids = results[results["_id"].astype(str).str.strip().ne("")].drop_duplicates(
        "_id", keep="last"
    ).set_index("_id")
    result_event_by_id = results_with_ids["_event"].to_dict()
    result_teams_by_id = results_with_ids.apply(
        lambda row: tuple(sorted([row["_home"], row["_away"]])), axis=1
    ).to_dict()
    output = []
    for (period, market), group in quotes.groupby(
        ["period", "market"], dropna=False, sort=True
    ):
        games = group.drop_duplicates("_quote_key")
        statuses = {}
        matched_quote_events = set()
        for _, quote in games.iterrows():
            quote_id = str(quote["_id"]).strip()
            if quote_id and quote_id in result_teams_by_id:
                quote_teams = tuple(sorted([quote["_home"], quote["_away"]]))
                if quote_teams == result_teams_by_id[quote_id]:
                    statuses[quote["_quote_key"]] = "GAME_ID"
                    # Stable IDs are authoritative when provider and settled
                    # feeds encode the tip on different UTC/Eastern dates.
                    matched_quote_events.add(result_event_by_id[quote_id])
                else:
                    statuses[quote["_quote_key"]] = "ID_TEAM_MISMATCH"
            else:
                matches = by_event.get(quote["_event"], [])
                if len(matches) == 1:
                    statuses[quote["_quote_key"]] = "EVENT_FALLBACK"
                    matched_quote_events.add(quote["_event"])
                elif len(matches) > 1:
                    statuses[quote["_quote_key"]] = "AMBIGUOUS"
                else:
                    statuses[quote["_quote_key"]] = "UNMATCHED"
        settled_events = set(results["_event"])
        matched_result_events = matched_quote_events & settled_events
        matched_id = sum(value == "GAME_ID" for value in statuses.values())
        matched_fallback = sum(value == "EVENT_FALLBACK" for value in statuses.values())
        id_team_mismatch = sum(value == "ID_TEAM_MISMATCH" for value in statuses.values())
        ambiguous = sum(value == "AMBIGUOUS" for value in statuses.values())
        unmatched = sum(value == "UNMATCHED" for value in statuses.values())
        settled_games = len(settled_events)
        settled_with_quote = len(matched_result_events)
        quote_games = len(games)
        output.append({
            "period": period, "market": market,
            "quote_games": quote_games, "matched_by_game_id": matched_id,
            "matched_by_event_fallback": matched_fallback,
            "game_id_team_mismatch": id_team_mismatch,
            "ambiguous_event_fallback": ambiguous, "unmatched_quote_games": unmatched,
            "settled_games": settled_games,
            "settled_games_with_quote": settled_with_quote,
            "settled_games_without_quote": max(0, settled_games - settled_with_quote),
            "settled_results_missing_game_id": int(
                results.loc[results["_id"].astype(str).str.strip().eq(""), "_event"].nunique()
            ),
            "match_rate_pct": round(100 * (matched_id + matched_fallback) / quote_games, 2) if quote_games else None,
            "historical_snapshot_rows": int(group["_timestamp_basis"].eq("HISTORICAL_SNAPSHOT_AT").sum()),
            "live_observation_rows": int(group["_timestamp_basis"].eq("LIVE_OBSERVED_AT").sum()),
            "invalid_historical_timestamp_rows": int(invalid_historical_counts.get((period, market), 0)),
            "status": (
                "AUDIT_AVAILABLE"
                if not ambiguous and not unmatched and not id_team_mismatch
                and not invalid_historical_counts.get((period, market), 0)
                else "MATCH_REVIEW_REQUIRED"
            ),
        })
    present_groups = {(row["period"], row["market"]) for row in output}
    settled_events = set(results["_event"])
    for (period, market), count in sorted(invalid_historical_counts.items()):
        if (period, market) in present_groups:
            continue
        output.append({
            "period": period, "market": market, "quote_games": 0,
            "matched_by_game_id": 0, "matched_by_event_fallback": 0,
            "game_id_team_mismatch": 0, "ambiguous_event_fallback": 0,
            "unmatched_quote_games": 0,
            "settled_games": len(settled_events), "settled_games_with_quote": 0,
            "settled_games_without_quote": len(settled_events), "match_rate_pct": None,
            "historical_snapshot_rows": 0, "live_observation_rows": 0,
            "invalid_historical_timestamp_rows": int(count),
            "status": "MATCH_REVIEW_REQUIRED",
        })
    return pd.DataFrame(output, columns=columns)


def build_bet_selection_market_price_slices(detail: pd.DataFrame):
    """Summarize each independently selected market/price cohort by actual price band."""
    columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "selection_rule", "rule_value", "market", "side", "price_band",
        "evaluation_dates", "games", "bets", "wins", "losses", "pushes",
        "win_rate_pct", "wilson_95_low_pct", "wilson_95_high_pct",
        "net_units", "roi_pct", "average_decimal_odds",
    ]
    if detail is None or detail.empty:
        return pd.DataFrame(columns=columns)
    required = {
        "model_version", "selection_rule", "rule_value", "date", "game_id",
        "market", "side", "best_decimal_odds", "outcome", "net_units",
    }
    if not required.issubset(detail.columns):
        return pd.DataFrame(columns=columns)
    rows = detail.copy()
    for column, default in (
        ("selection_scope", "ALL_MARKETS"),
        ("market_scope", "ALL"),
        ("price_scope", "ALL"),
    ):
        if column not in rows:
            rows[column] = default
    rows["best_decimal_odds"] = pd.to_numeric(rows["best_decimal_odds"], errors="coerce")
    rows["net_units"] = pd.to_numeric(rows["net_units"], errors="coerce").fillna(0.0)
    rows["outcome"] = pd.to_numeric(rows["outcome"], errors="coerce")
    rows = rows[rows["best_decimal_odds"].gt(1.0)].copy()
    if rows.empty:
        return pd.DataFrame(columns=columns)
    band_edges = [-float("inf"), 1.10, 1.25, 1.50, 1.75, 2.00, 2.50, float("inf")]
    band_labels = ["<1.10", "1.10-1.24", "1.25-1.49", "1.50-1.74", "1.75-1.99", "2.00-2.49", "2.50+"]
    rows["price_band"] = pd.cut(
        rows["best_decimal_odds"], bins=band_edges, labels=band_labels,
        right=False, include_lowest=True,
    ).astype(str)
    group_columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "selection_rule", "rule_value", "market", "side", "price_band",
    ]
    output = []
    for key, group in rows.groupby(group_columns, dropna=False, observed=True, sort=True):
        wins = int(group["outcome"].eq(1).sum())
        losses = int(group["outcome"].eq(0).sum())
        pushes = int(group["outcome"].isna().sum())
        bets = len(group)
        decided = wins + losses
        rate = wins / decided if decided else None
        if decided:
            z = 1.959963984540054
            denom = 1 + z * z / decided
            center = (rate + z * z / (2 * decided)) / denom
            radius = z * math.sqrt(rate * (1 - rate) / decided + z * z / (4 * decided * decided)) / denom
            ci_low, ci_high = 100 * (center - radius), 100 * (center + radius)
        else:
            ci_low = ci_high = None
        net_units = float(group["net_units"].sum())
        output.append({
            **dict(zip(group_columns, key)),
            "evaluation_dates": int(group["date"].nunique()),
            "games": int(group["game_id"].nunique()),
            "bets": bets, "wins": wins, "losses": losses, "pushes": pushes,
            "win_rate_pct": round(100 * rate, 2) if rate is not None else None,
            "wilson_95_low_pct": round(ci_low, 2) if ci_low is not None else None,
            "wilson_95_high_pct": round(ci_high, 2) if ci_high is not None else None,
            "net_units": round(net_units, 3),
            "roi_pct": round(100 * net_units / bets, 2) if bets else None,
            "average_decimal_odds": round(float(group["best_decimal_odds"].mean()), 4),
        })
    return pd.DataFrame(output, columns=columns)


def build_chronological_selection_validation(
    detail: pd.DataFrame,
    minimum_training_dates: int = 3,
    minimum_training_bets: int = 20,
    minimum_holdout_bets: int = 20,
    minimum_holdout_dates: int = 2,
    bootstrap_iterations: int = 2000,
    seed: int = 20261207,
):
    """Walk-forward select a rule using only prior dates, then score the next date.

    Each target slate date is held out. The rule is chosen using earlier settled
    dates only, ranking eligible rules by training win rate, then ROI, then
    sample size. Holdout outcomes never participate in rule selection.
    """
    summary_columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "training_minimum_dates", "training_minimum_bets",
        "holdout_minimum_bets", "holdout_minimum_dates", "holdout_dates",
        "holdout_bets", "holdout_wins", "holdout_losses", "holdout_pushes",
        "holdout_win_rate_pct", "holdout_wilson_95_low_pct",
        "holdout_wilson_95_high_pct", "holdout_date_block_95_low_pct",
        "holdout_date_block_95_high_pct", "date_block_ci_status",
        "holdout_net_units", "holdout_roi_pct", "selected_rule_sequence", "status",
    ]
    detail_columns = [
        "model_version", "selection_scope", "market_scope", "price_scope",
        "test_date", "selected_rule", "selected_rule_value",
        "training_dates", "training_bets", "training_wins", "training_losses",
        "training_pushes", "training_win_rate_pct", "training_roi_pct",
        "holdout_bets", "holdout_wins", "holdout_losses", "holdout_pushes",
        "holdout_win_rate_pct", "holdout_net_units", "holdout_roi_pct", "status",
    ]
    empty_summary = pd.DataFrame(columns=summary_columns)
    empty_detail = pd.DataFrame(columns=detail_columns)
    required = {
        "model_version", "selection_rule", "rule_value", "date", "game_id",
        "outcome", "net_units",
    }
    if detail is None or detail.empty or not required.issubset(detail.columns):
        return empty_summary, empty_detail

    rows = detail.copy()
    for column, default in (
        ("selection_scope", "ALL_MARKETS"),
        ("market_scope", "ALL"),
        ("price_scope", "ALL"),
    ):
        if column not in rows:
            rows[column] = default
    rows["date"] = pd.to_datetime(rows["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    rows["outcome"] = pd.to_numeric(rows["outcome"], errors="coerce")
    rows["net_units"] = pd.to_numeric(rows["net_units"], errors="coerce").fillna(0.0)
    rows = rows.dropna(subset=["date"]).copy()
    if rows.empty:
        return empty_summary, empty_detail

    scope_columns = ["model_version", "selection_scope", "market_scope", "price_scope"]
    detail_rows = []
    summary_rows = []
    import random
    rng = random.Random(seed)

    def wilson_interval(wins, losses):
        decided = wins + losses
        if not decided:
            return None, None
        rate = wins / decided
        z = 1.959963984540054
        denom = 1 + z * z / decided
        center = (rate + z * z / (2 * decided)) / denom
        radius = z * math.sqrt(rate * (1 - rate) / decided + z * z / (4 * decided * decided)) / denom
        return round(100 * (center - radius), 2), round(100 * (center + radius), 2)

    for scope_key, scope_rows in rows.groupby(scope_columns, dropna=False, sort=True):
        model_version, selection_scope, market_scope, price_scope = scope_key
        available_dates = sorted(scope_rows["date"].dropna().unique())
        if len(available_dates) <= int(minimum_training_dates):
            summary_rows.append({
                "model_version": model_version, "selection_scope": selection_scope,
                "market_scope": market_scope, "price_scope": price_scope,
                "training_minimum_dates": int(minimum_training_dates),
                "training_minimum_bets": int(minimum_training_bets),
                "holdout_minimum_bets": int(minimum_holdout_bets),
                "holdout_minimum_dates": int(minimum_holdout_dates),
                "holdout_dates": 0, "holdout_bets": 0, "holdout_wins": 0,
                "holdout_losses": 0, "holdout_pushes": 0,
                "holdout_win_rate_pct": None, "holdout_wilson_95_low_pct": None,
                "holdout_wilson_95_high_pct": None,
                "holdout_date_block_95_low_pct": None,
                "holdout_date_block_95_high_pct": None,
                "date_block_ci_status": "INSUFFICIENT_HISTORY_DATES",
                "holdout_net_units": 0.0, "holdout_roi_pct": None,
                "selected_rule_sequence": "", "status": "INSUFFICIENT_HISTORY_DATES",
            })
            continue
        for test_date in available_dates[int(minimum_training_dates):]:
            training = scope_rows[scope_rows["date"] < test_date]
            training_rule_rows = []
            for (rule, value), rule_rows in training.groupby(
                ["selection_rule", "rule_value"], dropna=False, sort=True
            ):
                wins = int(rule_rows["outcome"].eq(1).sum())
                losses = int(rule_rows["outcome"].eq(0).sum())
                pushes = int(rule_rows["outcome"].isna().sum())
                bets = len(rule_rows)
                decided = wins + losses
                dates = int(rule_rows["date"].nunique())
                net_units = float(rule_rows["net_units"].sum())
                if bets < int(minimum_training_bets) or dates < int(minimum_training_dates) or not decided:
                    continue
                training_rule_rows.append({
                    "selection_rule": rule, "rule_value": value,
                    "training_dates": dates, "training_bets": bets,
                    "training_wins": wins, "training_losses": losses,
                    "training_pushes": pushes,
                    "training_win_rate": wins / decided,
                    "training_roi": net_units / bets,
                })
            if not training_rule_rows:
                detail_rows.append({
                    "model_version": model_version, "selection_scope": selection_scope,
                    "market_scope": market_scope, "price_scope": price_scope,
                    "test_date": test_date, "status": "NO_QUALIFYING_TRAINING_RULE",
                })
                continue

            # Deterministic tie-breaking; only pre-test-date outcomes are used.
            chosen = sorted(
                training_rule_rows,
                key=lambda item: (
                    -item["training_win_rate"], -item["training_roi"],
                    -item["training_bets"], str(item["selection_rule"]), str(item["rule_value"]),
                ),
            )[0]
            holdout = scope_rows[
                scope_rows["date"].eq(test_date)
                & scope_rows["selection_rule"].eq(chosen["selection_rule"])
                & scope_rows["rule_value"].eq(chosen["rule_value"])
            ].copy()
            wins = int(holdout["outcome"].eq(1).sum())
            losses = int(holdout["outcome"].eq(0).sum())
            pushes = int(holdout["outcome"].isna().sum())
            bets = len(holdout)
            decided = wins + losses
            win_rate = wins / decided if decided else None
            net_units = float(holdout["net_units"].sum())
            detail_rows.append({
                "model_version": model_version, "selection_scope": selection_scope,
                "market_scope": market_scope, "price_scope": price_scope,
                "test_date": test_date,
                "selected_rule": chosen["selection_rule"],
                "selected_rule_value": chosen["rule_value"],
                "training_dates": chosen["training_dates"],
                "training_bets": chosen["training_bets"],
                "training_wins": chosen["training_wins"],
                "training_losses": chosen["training_losses"],
                "training_pushes": chosen["training_pushes"],
                "training_win_rate_pct": round(100 * chosen["training_win_rate"], 2),
                "training_roi_pct": round(100 * chosen["training_roi"], 2),
                "holdout_bets": bets, "holdout_wins": wins,
                "holdout_losses": losses, "holdout_pushes": pushes,
                "holdout_win_rate_pct": round(100 * win_rate, 2) if win_rate is not None else None,
                "holdout_net_units": round(net_units, 3),
                "holdout_roi_pct": round(100 * net_units / bets, 2) if bets else None,
                "status": "WALK_FORWARD_TEST" if bets else "NO_HOLDOUT_BETS",
            })

        scope_detail = [
            row for row in detail_rows
            if row.get("model_version") == model_version
            and row.get("selection_scope") == selection_scope
            and row.get("market_scope") == market_scope
            and row.get("price_scope") == price_scope
            and row.get("status") in ("WALK_FORWARD_TEST", "NO_HOLDOUT_BETS")
        ]
        tested = [row for row in scope_detail if int(row.get("holdout_bets", 0) or 0) > 0]
        holdout_bets = sum(int(row["holdout_bets"]) for row in tested)
        holdout_wins = sum(int(row["holdout_wins"]) for row in tested)
        holdout_losses = sum(int(row["holdout_losses"]) for row in tested)
        holdout_pushes = sum(int(row["holdout_pushes"]) for row in tested)
        decided = holdout_wins + holdout_losses
        win_rate = holdout_wins / decided if decided else None
        ci_low, ci_high = wilson_interval(holdout_wins, holdout_losses)
        blocks = [
            (int(row["holdout_wins"]), int(row["holdout_wins"]) + int(row["holdout_losses"]))
            for row in tested
        ]
        estimates = []
        if len(blocks) >= 2 and int(bootstrap_iterations) > 0:
            for _ in range(int(bootstrap_iterations)):
                sampled = [blocks[rng.randrange(len(blocks))] for _ in blocks]
                sample_decided = sum(block[1] for block in sampled)
                if sample_decided:
                    estimates.append(100.0 * sum(block[0] for block in sampled) / sample_decided)
        estimates.sort()
        block_low = round(estimates[int(.025 * (len(estimates) - 1))], 2) if estimates else None
        block_high = round(estimates[int(.975 * (len(estimates) - 1))], 2) if estimates else None
        block_status = (
            "AVAILABLE" if estimates else "SINGLE_DATE" if len(blocks) == 1
            else "NO_HOLDOUT_BETS" if not blocks else "UNAVAILABLE"
        )
        net_units = sum(float(row.get("holdout_net_units", 0) or 0) for row in tested)
        selected_rules = ";".join(
            f"{row.get('test_date')}:{row.get('selected_rule')}={row.get('selected_rule_value')}"
            for row in tested
        )
        holdout_dates = len(tested)
        status = (
            "WALK_FORWARD_EVALUATION_ONLY"
            if holdout_bets >= int(minimum_holdout_bets)
            and holdout_dates >= int(minimum_holdout_dates)
            else "INSUFFICIENT_SAMPLE"
            if tested else "NO_HOLDOUT_BETS"
            if any(row.get("selected_rule") is not None for row in scope_detail)
            else "NO_QUALIFYING_TRAINING_RULE"
        )
        summary_rows.append({
            "model_version": model_version, "selection_scope": selection_scope,
            "market_scope": market_scope, "price_scope": price_scope,
            "training_minimum_dates": int(minimum_training_dates),
            "training_minimum_bets": int(minimum_training_bets),
            "holdout_minimum_bets": int(minimum_holdout_bets),
            "holdout_minimum_dates": int(minimum_holdout_dates),
            "holdout_dates": holdout_dates, "holdout_bets": holdout_bets,
            "holdout_wins": holdout_wins, "holdout_losses": holdout_losses,
            "holdout_pushes": holdout_pushes,
            "holdout_win_rate_pct": round(100 * win_rate, 2) if win_rate is not None else None,
            "holdout_wilson_95_low_pct": ci_low,
            "holdout_wilson_95_high_pct": ci_high,
            "holdout_date_block_95_low_pct": block_low,
            "holdout_date_block_95_high_pct": block_high,
            "date_block_ci_status": block_status,
            "holdout_net_units": round(net_units, 3),
            "holdout_roi_pct": round(100 * net_units / holdout_bets, 2) if holdout_bets else None,
            "selected_rule_sequence": selected_rules,
            "status": status,
        })

    return (
        pd.DataFrame(summary_rows, columns=summary_columns),
        pd.DataFrame(detail_rows, columns=detail_columns),
    )


def build_hybrid_margin_total_backtest(
    backtest_rows: pd.DataFrame,
    minimum_sample: int = 100,
    bootstrap_iterations: int = 2000,
    seed: int = 20261207,
) -> pd.DataFrame:
    """Compare V1, V2 and cross-component hybrids on each exact paired cohort.

    Input must be the settled output of evaluate_backtest, which has already
    enforced strict pregame eligibility independently for V1 and every V2
    version. The hybrids are diagnostic combinations only: V2 margin + V1
    total, and V1 margin + V2 total. No parameters are fitted or promoted.
    """
    columns = [
        "model_version", "variant", "paired_games", "evaluation_dates",
        "margin_mae", "margin_rmse", "margin_bias", "winner_accuracy_pct",
        "total_mae", "total_rmse", "total_bias",
        "margin_mae_delta_vs_v1", "margin_game_ci95_low", "margin_game_ci95_high",
        "margin_date_block_ci95_low", "margin_date_block_ci95_high",
        "total_mae_delta_vs_v1", "total_game_ci95_low", "total_game_ci95_high",
        "total_date_block_ci95_low", "total_date_block_ci95_high",
        "date_block_ci_status", "status",
    ]
    empty = pd.DataFrame(columns=columns)
    required = {
        "game_id", "actual_margin_home", "actual_total",
        "projected_margin_home", "projected_total",
    }
    if not isinstance(backtest_rows, pd.DataFrame) or backtest_rows.empty:
        return empty
    if not required.issubset(backtest_rows.columns):
        return empty

    # Prefer immutable, versioned V2 snapshots. Use the legacy V2 pair only
    # when no versioned pair exists, so the same experiment is never double-counted.
    v2_pairs = []
    for margin_column in sorted(
        c for c in backtest_rows.columns
        if c.startswith("v2model_") and c.endswith("_projected_margin_home")
    ):
        prefix = margin_column[:-len("projected_margin_home")]
        total_column = prefix + "projected_total"
        if total_column in backtest_rows.columns:
            model_column = prefix.removesuffix("_projected_") + "_model"
            label = (
                str(backtest_rows[model_column].dropna().iloc[0])
                if model_column in backtest_rows and backtest_rows[model_column].notna().any()
                else prefix.removeprefix("v2model_").removesuffix("_projected_").rstrip("_")
            )
            v2_pairs.append((label, margin_column, total_column))
    if not v2_pairs and {"v2_projected_margin_home", "v2_projected_total"}.issubset(backtest_rows.columns):
        labels = (
            backtest_rows["v2_model"].dropna().astype(str).unique().tolist()
            if "v2_model" in backtest_rows else []
        )
        v2_pairs.append((labels[0] if labels else "legacy_v2", "v2_projected_margin_home", "v2_projected_total"))
    if not v2_pairs:
        return empty

    frame = backtest_rows.copy()
    for column in (
        "actual_margin_home", "actual_total", "projected_margin_home", "projected_total",
    ):
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    frame["_game_key"] = frame["game_id"].map(_game_key)
    date_column = next((c for c in ("date_result", "date_pred", "date") if c in frame), None)
    if date_column:
        frame["_evaluation_date"] = pd.to_datetime(
            frame[date_column], format="mixed", errors="coerce"
        ).dt.strftime("%Y-%m-%d")
    else:
        frame["_evaluation_date"] = None

    import random

    def date_block_ci(values: pd.Series, dates: pd.Series, local_seed: int):
        valid = pd.DataFrame({"delta": values, "date": dates}).dropna()
        groups = [
            group["delta"].astype(float).tolist()
            for _, group in valid.groupby("date", sort=True)
        ]
        if len(groups) < 2 or bootstrap_iterations < 1:
            return None, None
        rng = random.Random(local_seed)
        estimates = []
        for _ in range(int(bootstrap_iterations)):
            sampled = [groups[rng.randrange(len(groups))] for _ in groups]
            flattened = [value for group in sampled for value in group]
            if flattened:
                estimates.append(sum(flattened) / len(flattened))
        estimates.sort()
        return (
            round(estimates[int(.025 * (len(estimates) - 1))], 4),
            round(estimates[int(.975 * (len(estimates) - 1))], 4),
        )

    output = []
    for version_index, (version, margin_column, total_column) in enumerate(v2_pairs):
        paired = frame.dropna(subset=[
            "_game_key", "actual_margin_home", "actual_total",
            "projected_margin_home", "projected_total", margin_column, total_column,
        ]).copy()
        paired = paired[paired["_game_key"].astype(str).str.strip().ne("")]
        paired = paired.drop_duplicates("_game_key", keep="last")
        if paired.empty:
            continue

        actual_margin = paired["actual_margin_home"].astype(float)
        actual_total = paired["actual_total"].astype(float)
        v1_margin = paired["projected_margin_home"].astype(float)
        v1_total = paired["projected_total"].astype(float)
        v2_margin = pd.to_numeric(paired[margin_column], errors="coerce").astype(float)
        v2_total = pd.to_numeric(paired[total_column], errors="coerce").astype(float)
        variants = {
            "V1": (v1_margin, v1_total),
            "V2": (v2_margin, v2_total),
            "HYBRID_V2_MARGIN_V1_TOTAL": (v2_margin, v1_total),
            "HYBRID_V1_MARGIN_V2_TOTAL": (v1_margin, v2_total),
        }
        v1_margin_abs = (v1_margin - actual_margin).abs()
        v1_total_abs = (v1_total - actual_total).abs()
        dates = paired["_evaluation_date"]
        evaluation_dates = int(dates.dropna().nunique())
        for variant_index, (variant, (margin_prediction, total_prediction)) in enumerate(variants.items()):
            margin_error = margin_prediction - actual_margin
            total_error = total_prediction - actual_total
            margin_abs = margin_error.abs()
            total_abs = total_error.abs()
            margin_delta = margin_abs - v1_margin_abs
            total_delta = total_abs - v1_total_abs
            margin_game_ci = _paired_bootstrap_mean_ci(
                margin_delta, iterations=bootstrap_iterations,
                seed=seed + version_index * 17 + variant_index,
            )
            total_game_ci = _paired_bootstrap_mean_ci(
                total_delta, iterations=bootstrap_iterations,
                seed=seed + version_index * 17 + variant_index + 1000,
            )
            margin_date_ci = date_block_ci(
                margin_delta, dates, seed + version_index * 31 + variant_index
            )
            total_date_ci = date_block_ci(
                total_delta, dates, seed + version_index * 31 + variant_index + 1000
            )
            direction = _directional_accuracy(margin_prediction, actual_margin)
            output.append({
                "model_version": version,
                "variant": variant,
                "paired_games": int(len(paired)),
                "evaluation_dates": evaluation_dates,
                "margin_mae": round(float(margin_abs.mean()), 4),
                "margin_rmse": round(float((margin_error ** 2).mean() ** .5), 4),
                "margin_bias": round(float(margin_error.mean()), 4),
                "winner_accuracy_pct": direction["accuracy_pct"],
                "total_mae": round(float(total_abs.mean()), 4),
                "total_rmse": round(float((total_error ** 2).mean() ** .5), 4),
                "total_bias": round(float(total_error.mean()), 4),
                "margin_mae_delta_vs_v1": round(float(margin_delta.mean()), 4),
                "margin_game_ci95_low": margin_game_ci.get("ci_low"),
                "margin_game_ci95_high": margin_game_ci.get("ci_high"),
                "margin_date_block_ci95_low": margin_date_ci[0],
                "margin_date_block_ci95_high": margin_date_ci[1],
                "total_mae_delta_vs_v1": round(float(total_delta.mean()), 4),
                "total_game_ci95_low": total_game_ci.get("ci_low"),
                "total_game_ci95_high": total_game_ci.get("ci_high"),
                "total_date_block_ci95_low": total_date_ci[0],
                "total_date_block_ci95_high": total_date_ci[1],
                "date_block_ci_status": (
                    "AVAILABLE" if evaluation_dates >= 2 and dates.notna().all()
                    else "MISSING_DATES" if dates.isna().any()
                    else "INSUFFICIENT_DATES"
                ),
                "status": "INSUFFICIENT_SAMPLE" if len(paired) < int(minimum_sample) else "EVALUATION_ONLY",
            })
    return pd.DataFrame(output, columns=columns)


def build_hybrid_margin_total_comparison(
    rows: pd.DataFrame,
    blend_weights=(0.25, 0.50, 0.75),
    minimum_sample: int = 100,
) -> pd.DataFrame:
    """Score fixed V1/V2 blends on identical settled games; diagnostic, never fitted."""
    columns = [
        "model_version", "v2_weight", "v1_weight", "paired_games",
        "v1_margin_mae", "hybrid_margin_mae", "margin_mae_delta_vs_v1",
        "v1_total_mae", "hybrid_total_mae", "total_mae_delta_vs_v1",
        "hybrid_margin_rmse", "hybrid_total_rmse", "hybrid_margin_bias",
        "hybrid_total_bias", "v1_winner_accuracy_pct",
        "hybrid_winner_accuracy_pct", "winner_accuracy_delta_pp",
        "status", "promotion_eligible",
    ]
    if rows is None or rows.empty:
        return pd.DataFrame(columns=columns)
    required = {"projected_margin_home", "projected_total", "actual_margin_home", "actual_total"}
    if not required.issubset(rows.columns):
        return pd.DataFrame(columns=columns)
    candidates = [c for c in rows.columns if c.startswith("v2model_") and c.endswith("_projected_margin_home")]
    output = []
    for margin_col in sorted(candidates):
        prefix = margin_col[:-len("projected_margin_home")]
        total_col, model_col = prefix + "projected_total", prefix + "model"
        if total_col not in rows.columns:
            continue
        paired = rows.copy()
        numeric = ["projected_margin_home", "projected_total", "actual_margin_home", "actual_total", margin_col, total_col]
        for col in numeric:
            paired[col] = pd.to_numeric(paired[col], errors="coerce")
        paired = paired.dropna(subset=numeric)
        if paired.empty:
            continue
        version = str(paired[model_col].dropna().iloc[0]) if model_col in paired and paired[model_col].notna().any() else prefix.removeprefix("v2model_").rstrip("_")
        me1 = paired["projected_margin_home"] - paired["actual_margin_home"]
        te1 = paired["projected_total"] - paired["actual_total"]
        v1_direction = _directional_accuracy(paired["projected_margin_home"], paired["actual_margin_home"])
        for weight in blend_weights:
            weight = float(weight)
            if not 0.0 < weight < 1.0:
                continue
            margin = (1.0-weight)*paired["projected_margin_home"] + weight*paired[margin_col]
            total = (1.0-weight)*paired["projected_total"] + weight*paired[total_col]
            me, te = margin-paired["actual_margin_home"], total-paired["actual_total"]
            direction = _directional_accuracy(margin, paired["actual_margin_home"])
            n = len(paired)
            output.append({
                "model_version": version, "v2_weight": weight, "v1_weight": 1.0-weight,
                "paired_games": n, "v1_margin_mae": round(float(me1.abs().mean()), 3),
                "hybrid_margin_mae": round(float(me.abs().mean()), 3),
                "margin_mae_delta_vs_v1": round(float(me.abs().mean()-me1.abs().mean()), 3),
                "v1_total_mae": round(float(te1.abs().mean()), 3),
                "hybrid_total_mae": round(float(te.abs().mean()), 3),
                "total_mae_delta_vs_v1": round(float(te.abs().mean()-te1.abs().mean()), 3),
                "hybrid_margin_rmse": round(float((me**2).mean()**0.5), 3),
                "hybrid_total_rmse": round(float((te**2).mean()**0.5), 3),
                "hybrid_margin_bias": round(float(me.mean()), 3), "hybrid_total_bias": round(float(te.mean()), 3),
                "v1_winner_accuracy_pct": v1_direction["accuracy_pct"],
                "hybrid_winner_accuracy_pct": direction["accuracy_pct"],
                "winner_accuracy_delta_pp": round(direction["accuracy_pct"]-v1_direction["accuracy_pct"], 2) if direction["accuracy_pct"] is not None and v1_direction["accuracy_pct"] is not None else None,
                "status": "DIAGNOSTIC_ONLY" if n >= int(minimum_sample) else "INSUFFICIENT_SAMPLE",
                "promotion_eligible": False,
            })
    return pd.DataFrame(output, columns=columns)

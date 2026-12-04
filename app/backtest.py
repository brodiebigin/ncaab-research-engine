"""Persistent out-of-sample model evaluation; no parameter fitting occurs here."""
from pathlib import Path
import re
import pandas as pd

V2_FIELDS = (
    "v2_projected_home",
    "v2_projected_away",
    "v2_projected_margin_home",
    "v2_projected_total",
    "v2_projected_pace",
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


def update_projection_history(path: Path, projections: list[dict]) -> pd.DataFrame:
    """Keep the first pregame baseline and first pregame V2 projection independently.

    V2 was added after baseline history collection began. A later pre-tip run may
    therefore enrich an existing game's V2 fields without overwriting its original
    baseline prediction. Each model retains its own timestamp to make this explicit.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    new = pd.DataFrame(projections)
    if path.exists():
        old = pd.read_csv(path)
        combined = pd.concat([old, new], ignore_index=True)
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
        combined["projected_at_utc"], utc=True, errors="coerce"
    )
    combined = combined.sort_values(
        ["_projection_time"], na_position="last", kind="stable"
    )

    rows = []
    for game_id, group in combined.groupby("game_id", sort=False):
        baseline_candidates = group.dropna(
            subset=["projected_margin_home", "projected_total"]
        )
        if baseline_candidates.empty:
            base = group.iloc[0].drop(labels=["_projection_time"]).to_dict()
        else:
            base = baseline_candidates.iloc[0].drop(labels=["_projection_time"]).to_dict()

        v2_candidates = group.dropna(
            subset=["v2_projected_margin_home", "v2_projected_total"]
        ).copy() if {"v2_projected_margin_home", "v2_projected_total"}.issubset(group.columns) else pd.DataFrame()

        if not v2_candidates.empty:
            if "v2_projected_at_utc" in v2_candidates:
                v2_candidates["_v2_time"] = v2_candidates["v2_projected_at_utc"].where(
                    v2_candidates["v2_projected_at_utc"].notna(),
                    v2_candidates["projected_at_utc"],
                )
            else:
                v2_candidates["_v2_time"] = v2_candidates["projected_at_utc"]
            v2_candidates["_v2_time"] = pd.to_datetime(
                v2_candidates["_v2_time"], utc=True, errors="coerce"
            )
            v2 = v2_candidates.sort_values(
                "_v2_time", na_position="last", kind="stable"
            ).iloc[0]
            for field in V2_FIELDS:
                if field in v2.index and pd.notna(v2[field]):
                    base[field] = v2[field]
            base["v2_projected_at_utc"] = (
                v2.get("v2_projected_at_utc")
                if pd.notna(v2.get("v2_projected_at_utc"))
                else v2.get("projected_at_utc")
            )
        elif "v2_projected_at_utc" not in base:
            base["v2_projected_at_utc"] = pd.NA

        base["game_id"] = game_id
        rows.append(base)

    result = pd.DataFrame(rows)
    result.to_csv(path, index=False)
    return result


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
        return empty, {"status": "NO_SETTLED_GAMES", "games": 0}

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
    }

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
            summary.update({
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


def build_backtest_diagnostics(joined: pd.DataFrame) -> pd.DataFrame:
    """Descriptive error segments; small samples are never treated as calibrated edges."""
    columns = [
        "model_version", "segment_type", "segment", "games",
        "margin_mae", "margin_bias", "total_mae", "total_bias",
        "minimum_games_for_interpretation",
    ]
    if joined is None or joined.empty:
        return pd.DataFrame(columns=columns)

    work = joined.copy()
    work["tip_bucket"] = work.get("tip_time_pred", pd.Series("", index=work.index)).map(_tip_time_bucket)
    margin = pd.to_numeric(work.get("projected_margin_home"), errors="coerce").abs()
    total = pd.to_numeric(work.get("projected_total"), errors="coerce")
    work["margin_band"] = pd.cut(
        margin, bins=[-0.001, 3, 7, 12, float("inf")],
        labels=["UNDER_3", "3_TO_7", "7_TO_12", "12_PLUS"],
    ).astype("string").fillna("UNKNOWN")
    work["total_band"] = pd.cut(
        total, bins=[-float("inf"), 135, 150, 165, float("inf")],
        labels=["UNDER_135", "135_TO_150", "150_TO_165", "165_PLUS"],
    ).astype("string").fillna("UNKNOWN")

    specs = [
        ("tip_time_bucket", "tip_bucket"),
        ("absolute_projected_margin", "margin_band"),
        ("projected_total_band", "total_band"),
    ]
    output = []
    model_specs = [
        ("original_baseline_v1", "margin_error_home", "total_error"),
        ("experimental_interaction_v2", "v2_margin_error_home", "v2_total_error"),
    ]
    for model, margin_col, total_col in model_specs:
        if margin_col not in work or total_col not in work:
            continue
        model_rows = work.dropna(subset=[margin_col, total_col]).copy()
        if model_rows.empty:
            continue
        for segment_type, field in specs:
            for segment, group in model_rows.groupby(field, dropna=False, observed=True):
                if pd.isna(segment) or str(segment) == "UNKNOWN":
                    continue
                output.append({
                    "model_version": model,
                    "segment_type": segment_type,
                    "segment": str(segment),
                    "games": int(len(group)),
                    "margin_mae": round(float(pd.to_numeric(group[margin_col]).abs().mean()), 3),
                    "margin_bias": round(float(pd.to_numeric(group[margin_col]).mean()), 3),
                    "total_mae": round(float(pd.to_numeric(group[total_col]).abs().mean()), 3),
                    "total_bias": round(float(pd.to_numeric(group[total_col]).mean()), 3),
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
        ("experimental_interaction_v2", "margin", "v2_projected_margin_home", "actual_margin_home", "v2_margin_error_home"),
        ("experimental_interaction_v2", "total", "v2_projected_total", "actual_total", "v2_total_error"),
    ]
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


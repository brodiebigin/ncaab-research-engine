"""Persistent out-of-sample model evaluation; no parameter fitting occurs here."""
from pathlib import Path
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

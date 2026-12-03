"""Persistent out-of-sample model evaluation; no parameter fitting occurs here."""
from pathlib import Path
import pandas as pd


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
    if "projected_at_utc" in combined:
        combined = combined.sort_values("projected_at_utc", na_position="last")
    combined = combined.dropna(subset=["game_id"]).drop_duplicates("game_id", keep="first")
    combined.to_csv(path, index=False)
    return combined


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
    joined = preds.merge(scores, on="game_id", how="inner", suffixes=("_pred", "_result"))
    joined["home_score"] = pd.to_numeric(joined.get("home_score"), errors="coerce")
    joined["away_score"] = pd.to_numeric(joined.get("away_score"), errors="coerce")
    joined = joined.dropna(subset=["home_score", "away_score", "projected_margin_home", "projected_total"])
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
    n = len(joined)
    summary = {
        "status": "INSUFFICIENT_SAMPLE" if n < 100 else "EVALUATION_ONLY",
        "games": n,
        "baseline_v1_margin_mae": round(float(joined["abs_margin_error"].mean()), 3),
        "baseline_v1_margin_bias": round(float(joined["margin_error_home"].mean()), 3),
        "baseline_v1_total_mae": round(float(joined["abs_total_error"].mean()), 3),
        "baseline_v1_total_bias": round(float(joined["total_error"].mean()), 3),
        "parameter_fitting": False,
    }
    if {"v2_projected_margin_home", "v2_projected_total"}.issubset(joined.columns):
        v2_rows = joined.dropna(subset=["v2_projected_margin_home", "v2_projected_total"]).copy()
        if not v2_rows.empty:
            v2_rows["v2_margin_error_home"] = pd.to_numeric(v2_rows["v2_projected_margin_home"], errors="coerce") - v2_rows["actual_margin_home"]
            v2_rows["v2_total_error"] = pd.to_numeric(v2_rows["v2_projected_total"], errors="coerce") - v2_rows["actual_total"]
            joined = joined.merge(
                v2_rows[["game_id", "v2_margin_error_home", "v2_total_error"]],
                on="game_id", how="left",
            )
            summary.update({
                "experimental_v2_games": len(v2_rows),
                "experimental_v2_margin_mae": round(float(v2_rows["v2_margin_error_home"].abs().mean()), 3),
                "experimental_v2_margin_bias": round(float(v2_rows["v2_margin_error_home"].mean()), 3),
                "experimental_v2_total_mae": round(float(v2_rows["v2_total_error"].abs().mean()), 3),
                "experimental_v2_total_bias": round(float(v2_rows["v2_total_error"].mean()), 3),
            })
    return joined, summary

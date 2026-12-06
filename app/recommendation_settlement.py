"""Settlement bridge for timestamped recommendation-ledger entries."""
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import pandas as pd

from .recommendation_ledger import append_recommendation_events


def settle_recommendation_ledger(path: Path, scores: dict, scores_by_pair: dict | None = None):
    """Append verified final-score settlements for full-game recommendations.

    Does not settle first-half or parlay-leg candidates as separate wagers.
    Repeated runs are idempotent for the same recommendation snapshot and
    final score. A changed score produces a new immutable settlement event.
    """
    from .settle import _game_key, _settle, _valid_final_score, _profit
    from models.projection import _norm_team

    path = Path(path)
    if not path.exists():
        return []
    frame = pd.read_csv(path, dtype=str).fillna("")
    if frame.empty:
        return []
    existing_ids = set(frame.get("event_id", pd.Series(dtype=str)).astype(str))
    placed_ids = set(
        frame.loc[
            frame.get("event_type", pd.Series(dtype=str)).astype(str).str.lower().eq("placement")
            & frame.get("placed_by_user", pd.Series(dtype=str)).astype(str).str.lower().isin({"true", "1", "yes"}),
            "recommendation_id",
        ].astype(str)
    ) if {"event_type", "placed_by_user", "recommendation_id"}.issubset(frame.columns) else set()
    additions, updates = [], []
    now = datetime.now(timezone.utc).isoformat()
    for row in frame.to_dict("records"):
        if str(row.get("event_type", "")).lower() != "recommendation":
            continue
        if str(row.get("purpose", "")).lower() == "pass":
            continue
        if str(row.get("period", "ft")).lower() not in {"", "ft", "full_game", "game"}:
            continue
        game_id = _game_key(row.get("game_id", ""))
        score = scores.get(game_id) if game_id else None
        if not score and scores_by_pair:
            home = _norm_team(row.get("home_team", ""))
            away = _norm_team(row.get("away_team", ""))
            if home and away:
                score = scores_by_pair.get((home, away))
                if score is None:
                    reverse = scores_by_pair.get((away, home))
                    if reverse is not None:
                        score = {"home_score": reverse["away_score"], "away_score": reverse["home_score"]}
        if not score or not _valid_final_score(score):
            continue
        settlement_row = dict(row)
        if not str(settlement_row.get("line", "")).strip():
            # Empty CSV cells are strings after fillna; the legacy grader treats
            # an empty line as invalid rather than a genuinely absent ML line.
            settlement_row["line"] = None
        result = _settle(settlement_row, score)
        if result not in {"win", "loss", "push"}:
            continue
        fingerprint = "|".join(str(value) for value in (
            row.get("event_id", ""), game_id, score.get("home_score"),
            score.get("away_score"), result,
        ))
        event_id = "settlement-" + sha256(fingerprint.encode()).hexdigest()[:24]
        if event_id in existing_ids:
            continue
        profit = ""
        is_unplaced_b_tier = (
            str(row.get("bucket", "")).lower() == "b_tier"
            and str(row.get("placed_by_user", "")).lower() not in {"true", "1", "yes"}
            and str(row.get("recommendation_id", "")) not in placed_ids
        )
        stake = "" if is_unplaced_b_tier else str(row.get("stake_units", "")).strip()
        odds = str(row.get("odds", "")).strip()
        odds_format = str(row.get("odds_format", "")).strip() or "american"
        if stake and odds:
            try:
                profit = round(_profit(float(stake), float(odds), result, odds_format), 4)
            except (TypeError, ValueError, OverflowError, ZeroDivisionError):
                profit = ""
        event = {
            "event_id": event_id,
            "recommendation_id": row.get("recommendation_id", ""),
            "event_type": "settlement",
            "recorded_at_utc": now,
            "game_date": row.get("game_date", ""),
            "game_id": game_id,
            "away_team": row.get("away_team", ""),
            "home_team": row.get("home_team", ""),
            "purpose": row.get("purpose", ""),
            "bucket": row.get("bucket", ""),
            "result": result.upper(),
            "stake_units": stake,
            "profit_units": profit,
            "notes": f"Verified final score {score.get('away_score')}-{score.get('home_score')}; recommendation snapshot {row.get('event_id')}.",
        }
        additions.append(event)
        existing_ids.add(event_id)
        updates.append({
            "recommendation_id": row.get("recommendation_id", ""),
            "game_id": game_id,
            "result": result.upper(),
            "profit_units": profit,
        })
    if additions:
        append_recommendation_events(path, additions)
    return updates

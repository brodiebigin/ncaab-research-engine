"""Auditable recommendation-level performance summaries.

Recommendation outcomes are counted once per recommendation_id. User-placed
tickets remain outside this module; this measures the analyst recommendation
ledger, not ticket-level betting ROI.
"""
from collections import defaultdict

RESULTS = {"WIN", "LOSS", "PUSH", "VOID"}


def _text(value):
    if value is None:
        return ""
    return str(value).strip()


def _number(value):
    raw = _text(value)
    if not raw:
        return None
    try:
        result = float(raw)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def _timestamp(row):
    return _text(row.get("recorded_at_utc"))


def build_recommendation_performance(events):
    """Return grouped summaries and one-row-per-recommendation detail.

    The latest recommendation snapshot for an ID is the priced recommendation
    being evaluated. The latest later settlement/correction/withdrawal event
    supplies its outcome. Blank correction fields do not erase prior verified
    settlement values. Missing results, stake, or profit remain unknown.
    """
    grouped = {}
    lifecycle = defaultdict(list)
    for row in events or []:
        event_type = _text(row.get("event_type")).lower()
        recommendation_id = _text(row.get("recommendation_id"))
        if not recommendation_id:
            continue
        if event_type == "recommendation":
            current = grouped.get(recommendation_id)
            if current is None or _timestamp(row) >= _timestamp(current):
                grouped[recommendation_id] = dict(row)
        elif event_type in {"placement", "settlement", "correction", "withdrawal"}:
            lifecycle[recommendation_id].append(dict(row))

    detail = []
    for recommendation_id, recommendation in grouped.items():
        rec_time = _timestamp(recommendation)
        later_events = sorted(
            (event for event in lifecycle[recommendation_id]
             if _timestamp(event) >= rec_time),
            key=_timestamp,
        )
        outcome = {}
        withdrawn = False
        placed_by_user = _text(recommendation.get("placed_by_user")).lower() in {"true", "1", "yes"}
        for event in later_events:
            if _text(event.get("event_type")).lower() == "withdrawal":
                withdrawn = True
            if (_text(event.get("event_type")).lower() == "placement"
                    and _text(event.get("placed_by_user")).lower() in {"true", "1", "yes"}):
                placed_by_user = True
            for field in ("result", "profit_units", "stake_units"):
                if _text(event.get(field)):
                    outcome[field] = event[field]
        result = _text(outcome.get("result") or recommendation.get("result")).upper()
        if withdrawn:
            result = "WITHDRAWN"
        if result not in RESULTS and result != "WITHDRAWN":
            result = "PENDING"
        profit = _number(outcome.get("profit_units") or recommendation.get("profit_units"))
        stake = _number(outcome.get("stake_units") or recommendation.get("stake_units"))
        if _text(recommendation.get("bucket")).lower() == "b_tier" and not placed_by_user:
            # B-tier is a zero-unit research bucket unless the user explicitly placed it.
            stake = None
            profit = None
        detail.append({
            "recommendation_id": recommendation_id,
            "game_date": recommendation.get("game_date", ""),
            "game_id": recommendation.get("game_id", ""),
            "matchup": f"{_text(recommendation.get('away_team'))} at {_text(recommendation.get('home_team'))}".strip(),
            "purpose": _text(recommendation.get("purpose")) or "other",
            "bucket": _text(recommendation.get("bucket")) or "unclassified",
            "market": recommendation.get("market", ""),
            "period": recommendation.get("period", ""),
            "side": recommendation.get("side", ""),
            "line": recommendation.get("line", ""),
            "book": recommendation.get("book", ""),
            "odds": recommendation.get("odds", ""),
            "odds_format": recommendation.get("odds_format", ""),
            "recorded_at_utc": rec_time,
            "result": result,
            "model_probability": _number(recommendation.get("model_probability")),
            "probability_status": recommendation.get("probability_status", ""),
            "stake_units": stake,
            "profit_units": profit,
        })

    summaries = []
    for dimension in ("purpose", "bucket"):
        categories = sorted({row[dimension] for row in detail})
        for category in categories:
            rows = [row for row in detail if row[dimension] == category]
            settled = [row for row in rows if row["result"] in RESULTS]
            wins = sum(row["result"] == "WIN" for row in settled)
            losses = sum(row["result"] == "LOSS" for row in settled)
            pushes = sum(row["result"] == "PUSH" for row in settled)
            voids = sum(row["result"] == "VOID" for row in settled)
            known_profit = [row for row in settled if row["profit_units"] is not None]
            known_stake = [row for row in settled if row["stake_units"] is not None]
            complete_units = len(known_profit) == len(settled) and len(known_stake) == len(settled) and bool(settled)
            profit_sum = sum(row["profit_units"] for row in known_profit) if known_profit else None
            stake_sum = sum(row["stake_units"] for row in known_stake) if known_stake else None
            summaries.append({
                "group_by": dimension,
                "category": category,
                "recommendations": len(rows),
                "settled": len(settled),
                "pending": sum(row["result"] == "PENDING" for row in rows),
                "withdrawn": sum(row["result"] == "WITHDRAWN" for row in rows),
                "wins": wins,
                "losses": losses,
                "pushes": pushes,
                "voids": voids,
                "win_pct_ex_push": round(100 * wins / (wins + losses), 2) if wins + losses else None,
                "profit_units_known": len(known_profit),
                "stake_units_known": len(known_stake),
                "profit_units": round(profit_sum, 4) if complete_units else None,
                "stake_units": round(stake_sum, 4) if complete_units else None,
                "roi_pct": round(100 * profit_sum / stake_sum, 2)
                    if complete_units and stake_sum not in (None, 0) else None,
                "units_status": "COMPLETE_RECORDED_UNITS" if complete_units else "INCOMPLETE_UNITS_NOT_ESTIMATED",
            })
    return summaries, sorted(detail, key=lambda row: (row["game_date"], row["recorded_at_utc"], row["recommendation_id"]))

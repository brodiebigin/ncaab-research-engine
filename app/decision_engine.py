"""Transparent decision layer: preserves raw model outputs and blocks false certainty.

This layer ranks research workload and explains gates. It does not alter V1/V2,
fit weights, or authorize official bets while calibration and evidence gates fail.
"""
from datetime import datetime, timezone
from models.projection import _norm_team


def _number(value):
    try:
        number = float(value)
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _parse_time(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _game_key(row):
    return str(row.get("game_id") or "")


def _pair_key(row):
    """Provider game IDs differ; canonical team pair is joined via shared team aliases."""
    names = []
    for field in ("home_team", "away_team"):
        value = _norm_team(row.get(field) or "")
        if not value:
            return None
        names.append(value)
    return tuple(names)


def build_decision_ledger(evaluations, research_rows, projections, as_of_utc=None):
    """Create one auditable decision row per V1 market evaluation.

    EV is a model-screening statistic only. The ledger explicitly prevents it
    from becoming an official recommendation absent calibration and completed
    research. No subjective factor is converted to points or probability.
    """
    as_of = _parse_time(as_of_utc) or datetime.now(timezone.utc)
    research = {_game_key(row): row for row in (research_rows or [])}
    projection = {_game_key(row): row for row in (projections or [])}
    research_by_pair = {_pair_key(row): row for row in (research_rows or []) if _pair_key(row)}
    projection_by_pair = {_pair_key(row): row for row in (projections or []) if _pair_key(row)}
    output = []

    for market in evaluations or []:
        if market.get("model_version") != "original_baseline_v1":
            continue
        game_id = _game_key(market)
        pair_key = _pair_key(market)
        dossier = research.get(game_id) or research_by_pair.get(pair_key) or {}
        proj = projection.get(game_id) or projection_by_pair.get(pair_key) or {}
        schedule_game_id = _game_key(proj) or _game_key(dossier)
        ev = _number(market.get("expected_value_per_unit"))
        gap = _number(market.get("model_market_gap_points"))
        captured = _parse_time(market.get("captured_at") or market.get("timestamp"))
        age_minutes = ((as_of - captured).total_seconds() / 60.0) if captured else None

        blockers = [
            "V1 probability calibration is not established",
            "Player availability and expected rotation impact are not independently cleared",
            "Source-backed tactical/coaching review is incomplete",
        ]
        if not dossier:
            blockers.append("No game-specific investigative dossier matched")
        else:
            if dossier.get("venue_metadata_source") in (None, "", "NOT_AVAILABLE"):
                blockers.append("Venue and local tip-time context are not fully verified")
            if dossier.get("travel_assessment", "").startswith("UNKNOWN"):
                blockers.append("Travel route/time-zone burden remains unknown")
            if not dossier.get("availability_alert_count"):
                blockers.append("No matched alert is not proof of full player availability")
            if dossier.get("qualitative_research_status") != "COMPLETE_SOURCE_BACKED_REVIEW":
                blockers.append("Investigative dossier is partial, not a completed handicap")
            if dossier.get("four_factors_source") in (None, "", "NOT_AVAILABLE"):
                blockers.append("Team Four Factors profile unavailable; matchup style review is incomplete")
            if dossier.get("availability_alert_count") and not dossier.get("availability_alert_player_profile_matches"):
                blockers.append("Availability alert has no exact player-season profile match; role impact remains unquantified")
            if dossier.get("availability_alert_player_profile_matches") and "STALE_CACHE" in str(dossier.get("player_profile_source_status", "")):
                blockers.append("Matched player-season profile is from a stale cache; refresh before relying on role context")
        if age_minutes is None:
            blockers.append("Market capture timestamp unavailable; freshness cannot be verified")
        elif age_minutes < -5:
            blockers.append("Market timestamp is in the future; timestamp integrity requires review")
        elif age_minutes > 90:
            blockers.append("Market snapshot is older than 90 minutes; reprice before any decision")
        if not proj or str(proj.get("pregame_eligible", True)).lower() not in ("true", "1", "yes"):
            blockers.append("No eligible pregame projection for this matchup")
        if market.get("market_gap_review") or (gap is not None and gap >= 12):
            blockers.append("Large model/market disagreement requires an independent explanation")

        if ev is None or ev <= 0:
            screen = "PASS_MODEL_SCREEN"
        elif market.get("market_gap_review"):
            screen = "DISAGREEMENT_REVIEW"
        elif ev >= 0.03:
            screen = "RESEARCH_PRIORITY"
        else:
            screen = "LOW_EDGE_WATCH"
        output.append({
            "game_id": game_id,
            "schedule_game_id": schedule_game_id or None,
            "date": market.get("date"),
            "home_team": market.get("home_team"),
            "away_team": market.get("away_team"),
            "model_version": "original_baseline_v1",
            "book": market.get("book"),
            "period": market.get("period"),
            "market": market.get("market"),
            "side": market.get("side"),
            "line": market.get("line"),
            "odds": market.get("odds"),
            "captured_at": market.get("captured_at") or market.get("timestamp"),
            "market_age_minutes": round(age_minutes, 1) if age_minutes is not None else None,
            "v1_model_probability": market.get("model_probability"),
            "break_even_probability": market.get("break_even_probability"),
            "raw_model_edge_probability": market.get("edge_probability"),
            "raw_model_ev_per_unit": ev,
            "model_market_gap_points": gap,
            "screen_status": screen,
            "decision_tier": "NOT_ELIGIBLE_FOR_OFFICIAL_CARD",
            "decision_confidence": "NOT_RATED_UNCALIBRATED",
            "official_bet_authorized": False,
            "blocker_count": len(blockers),
            "decision_blockers": " | ".join(blockers),
            "research_status": dossier.get("qualitative_research_status", "NO_DOSSIER"),
            "four_factors_status": dossier.get("four_factors_interpretation", "UNKNOWN_NO_DOSSIER"),
            "availability_alert_player_profile_matches": dossier.get("availability_alert_player_profile_matches", 0),
            "player_profile_status": dossier.get("player_profile_interpretation", "UNKNOWN_NO_DOSSIER"),
            "player_profile_source_status": dossier.get("player_profile_source_status", "UNKNOWN_NO_DOSSIER"),
            "player_profile_fetched_at_utc": dossier.get("player_profile_fetched_at_utc", ""),
            "availability_status": "ALERTS_PRESENT_REQUIRES_PLAYER_IMPACT_REVIEW" if dossier.get("availability_alert_count") else "UNVERIFIED_NOT_ALL_CLEAR",
            "v2_margin": proj.get("v2_projected_margin_home"),
            "v1_margin": proj.get("projected_margin_home"),
            "v2_total": proj.get("v2_projected_total"),
            "v1_total": proj.get("projected_total"),
            "v2_is_diagnostic_only": True,
        })

    # Stable research queue: disagreement first, then positive raw EV. This is
    # workload prioritization, not a probability ranking or betting card.
    priority = {"DISAGREEMENT_REVIEW": 0, "RESEARCH_PRIORITY": 1,
                "LOW_EDGE_WATCH": 2, "PASS_MODEL_SCREEN": 3}
    output.sort(key=lambda row: (
        priority.get(row["screen_status"], 9),
        -(row["raw_model_ev_per_unit"] if row["raw_model_ev_per_unit"] is not None else -999),
        row["date"] or "", row["home_team"] or "",
    ))
    for index, row in enumerate(output, start=1):
        row["research_queue_rank"] = index
    return output

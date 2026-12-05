"""Transparent model-screen ledger; independent matchup review remains a separate route.

This layer preserves raw model outputs, ranks research workload, and explains
price/evidence blockers. It does not alter V1/V2, fit weights, or authorize
automated model-only wagers. A model PASS is not a final human handicap decision.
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


def _market_quality_key(row):
    """Join a quality quote to an evaluated selection using canonical selected-side line."""
    game_id = str(row.get("game_id") or "").strip().lower()
    book = str(row.get("book") or "").strip().lower()
    period = str(row.get("period") or "").strip().lower()
    market = str(row.get("market") or "").strip().lower()
    side = str(row.get("side") or "").strip().lower()
    if not all((game_id, book, period, market, side)):
        return None
    line = _number(row.get("line"))
    convention = str(row.get("line_convention") or "home_handicap").strip().lower()
    if market == "spread" and side == "away" and convention != "selected_side" and line is not None:
        line = -line
    return game_id, book, period, market, side, round(line, 4) if line is not None else None


def build_decision_ledger(evaluations, research_rows, projections, as_of_utc=None, market_quality_rows=None):
    """Create one auditable decision row per V1 market evaluation.

    EV is a model-screening statistic only. This ledger cannot authorize an
    automated model wager; it separates hard execution gates from research
    warnings so an independent human handicap remains possible. No subjective
    factor is converted to points or probability.
    """
    as_of = _parse_time(as_of_utc) or datetime.now(timezone.utc)
    market_quality_provided = market_quality_rows is not None
    market_quality = {
        _market_quality_key(row): row
        for row in (market_quality_rows or [])
        if _market_quality_key(row) is not None
    }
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
        provider_captured = _parse_time(market.get("captured_at") or market.get("timestamp"))
        observed_captured = _parse_time(market.get("observed_at"))
        timestamp_basis = (
            "PROVIDER_CAPTURE_TIMESTAMP" if provider_captured is not None
            else "ENGINE_OBSERVATION_TIMESTAMP" if observed_captured is not None
            else "UNKNOWN_TIMESTAMP"
        )
        # Only a provider-supplied timestamp can establish sportsbook quote age.
        # Engine observation time is retained as provenance, never freshness evidence.
        age_minutes = ((as_of - provider_captured).total_seconds() / 60.0) if provider_captured else None
        quality = market_quality.get(_market_quality_key(market)) if market_quality_provided else None
        quality_flags = {
            flag for flag in str((quality or {}).get("market_quality_flags", "")).split("|")
            if flag and flag != "NO_FLAG_IN_OBSERVED_SAMPLE"
        }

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
        if timestamp_basis == "ENGINE_OBSERVATION_TIMESTAMP":
            blockers.append("Engine observation time does not establish sportsbook quote freshness; provider capture timestamp is required")
        if age_minutes is None:
            blockers.append("Market quote timestamp unavailable; freshness cannot be verified")
        elif age_minutes < -5:
            blockers.append("Market timestamp is in the future; timestamp integrity requires review")
        elif age_minutes > 45:
            blockers.append("Market snapshot is older than 45 minutes; reprice before any decision")
        if market_quality_provided and quality is None:
            blockers.append("Cross-book quote-quality evidence did not match this exact book, market, side, and line")
        if quality is not None:
            if "UNKNOWN_TIMESTAMP" in quality_flags:
                blockers.append("Cross-book quote timestamp is unknown; freshness cannot be independently verified")
            if "STALE_OR_FUTURE_TIMESTAMP" in quality_flags:
                blockers.append("Cross-book quote is stale or future-dated; reprice before any decision")
            if "LOW_BOOK_COVERAGE" in quality_flags:
                blockers.append("Fewer than two fresh books quote this exact line and side; independent price corroboration is limited")
            if "LINE_OUTLIER" in quality_flags:
                blockers.append("Quoted line is an outlier versus the fresh cross-book sample; verify line mapping and price")
            if "WIDE_PRICE_DISPERSION" in quality_flags:
                blockers.append("Wide price dispersion at the same line requires manual market review")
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
        # Candidate discovery is deliberately less restrictive than official approval.
        # A credible positive raw-EV screen remains visible when optional evidence is missing;
        # price freshness, projection eligibility, negative EV, and major disagreement
        # still determine whether it is a B-tier research candidate or a watchlist item.
        if ev is None or ev <= 0:
            # A model-only result cannot close the independent matchup review.
            candidate_tier = "MODEL_SCREEN_PASS_RESEARCH_REMAINS_OPEN"
            candidate_reason = "V1 did not identify positive raw EV; this closes only the V1 screen, not independent matchup research."
        elif market.get("market_gap_review") or (gap is not None and gap >= 12):
            candidate_tier = "DISAGREEMENT_REVIEW"
            candidate_reason = "Large model/market disagreement needs independent explanation."
        elif not proj or str(proj.get("pregame_eligible", True)).lower() not in ("true", "1", "yes"):
            candidate_tier = "PASS"
            candidate_reason = "No eligible pregame projection."
        elif age_minutes is None or age_minutes < -5 or age_minutes > 45 or "STALE_OR_FUTURE_TIMESTAMP" in quality_flags or "UNKNOWN_TIMESTAMP" in quality_flags:
            candidate_tier = "WATCHLIST_REPRICE_REQUIRED"
            candidate_reason = "Potential model edge retained, but executable price freshness is unverified."
        elif ev >= 0.03:
            candidate_tier = "B_TIER_RESEARCH"
            candidate_reason = "Positive raw-EV candidate; complete the listed research gaps and independently verify the price before any wager."
        else:
            candidate_tier = "WATCHLIST_LOW_EDGE"
            candidate_reason = "Positive but below the 3% raw-EV research-priority threshold."

        soft_gap_markers = (
            "V1 probability calibration", "Player availability", "No matched alert",
            "not proof of full player availability", "Venue and local tip-time",
            "Travel route/time-zone", "Investigative dossier",
            "No game-specific investigative dossier", "Source-backed tactical/coaching review",
            "Four Factors profile unavailable", "exact player-season profile match",
            "stale cache; refresh before relying on role context",
            "Fewer than two fresh books", "Wide price dispersion",
            "outlier versus the fresh cross-book sample",
            "Cross-book quote-quality evidence did not match",
            "Large model/market disagreement",
        )
        research_gaps = [item for item in blockers if any(marker.lower() in item.lower() for marker in soft_gap_markers)]
        hard_blockers = [item for item in blockers if item not in research_gaps]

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
            "market_timestamp_basis": timestamp_basis,
            "market_quality_status": "MATCHED" if quality is not None else ("NO_MATCH" if market_quality_provided else "NOT_REQUESTED"),
            "market_quality_flags": "|".join(sorted(quality_flags)) if quality is not None else "",
            "market_quality_quote_age_minutes": (quality or {}).get("quote_age_minutes"),
            "market_quality_timestamp_basis": (quality or {}).get("quote_timestamp_basis", "UNKNOWN"),
            "market_quality_fresh_book_count": (quality or {}).get("book_count"),
            "market_quality_comparable_book_count": (quality or {}).get("comparable_book_count"),
            "market_quality_observed_book_count": (quality or {}).get("observed_book_count"),
            "best_available_book": (quality or {}).get("best_available_book"),
            "best_available_decimal_odds": (quality or {}).get("best_available_decimal_odds"),
            "best_available_line": (quality or {}).get("best_available_line"),
            "v1_model_probability": market.get("model_probability"),
            "break_even_probability": market.get("break_even_probability"),
            "raw_model_edge_probability": market.get("edge_probability"),
            "raw_model_ev_per_unit": ev,
            "model_market_gap_points": gap,
            "screen_status": screen,
            "candidate_tier": candidate_tier,
            "candidate_tier_reason": candidate_reason,
            "research_gaps": " | ".join(research_gaps),
            "decision_tier": "NOT_ELIGIBLE_FOR_AUTOMATED_MODEL_CARD",
            "decision_confidence": "MODEL_UNCALIBRATED_ANALYST_REVIEW_REQUIRED",
            "official_bet_authorized": False,
            "independent_research_status": "OPEN_FOR_ANALYST_REVIEW",
            "model_screen_result": "POSITIVE_RAW_EV" if ev is not None and ev > 0 else "NO_POSITIVE_RAW_EV",
            "market_actionability": "FRESHNESS_AND_EXACT_PRICE_CHECK_REQUIRED" if age_minutes is None or age_minutes < -5 or age_minutes > 45 else "PRICE_FRESHNESS_PASSED_RECHECK_BOOK_AND_LINE",
            "blocker_count": len(hard_blockers),
            "decision_blockers": " | ".join(hard_blockers),
            "hard_gate_status": "BLOCKED_HARD_GATE" if hard_blockers else "READY_FOR_HUMAN_ANALYST_DECISION",
            "human_analyst_review_required": True,
            "human_analyst_decision_allowed_after_hard_gates": not bool(hard_blockers),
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

    # Preserve pregame projections even when the odds provider returned no usable
    # market quote. These are explicitly unpriced watchlist rows, never EV claims.
    represented_pairs = {_pair_key(row) for row in output if _pair_key(row)}
    # Suppress duplicate unpriced placeholders for a matchup already represented
    # by an evaluated market in the opposite provider orientation. This does not
    # join or reinterpret the reversed market; it only avoids duplicate rows.
    represented_unordered_pairs = {
        frozenset(_pair_key(row)) for row in output if _pair_key(row)
    }
    represented_ids = {_game_key(row) for row in output}
    for proj in projections or []:
        if str(proj.get("pregame_eligible", True)).lower() not in ("true", "1", "yes"):
            continue
        pair = _pair_key(proj)
        game_id = _game_key(proj)
        if game_id in represented_ids or (pair and pair in represented_pairs) or (pair and frozenset(pair) in represented_unordered_pairs):
            continue
        output.append({
            "game_id": game_id,
            "schedule_game_id": game_id or None,
            "date": proj.get("date"),
            "home_team": proj.get("home_team"),
            "away_team": proj.get("away_team"),
            "model_version": "original_baseline_v1",
            "book": None, "period": None, "market": None, "side": None,
            "line": None, "odds": None, "captured_at": None,
            "market_age_minutes": None, "market_timestamp_basis": "UNKNOWN_TIMESTAMP",
            "market_quality_status": "NOT_REQUESTED", "market_quality_flags": "",
            "v1_model_probability": None, "break_even_probability": None,
            "raw_model_edge_probability": None, "raw_model_ev_per_unit": None,
            "model_market_gap_points": None,
            "screen_status": "NO_MARKET_PRICE",
            "candidate_tier": "RESEARCH_ONLY_NO_MARKET_PRICE",
            "candidate_tier_reason": "Pregame matchup retained for independent research; no usable current sportsbook line is available, so price, edge, and EV cannot be assessed.",
            "research_gaps": "Current executable sportsbook price unavailable",
            "decision_tier": "NOT_ELIGIBLE_FOR_AUTOMATED_MODEL_CARD",
            "decision_confidence": "PRICE_UNAVAILABLE_ANALYST_REVIEW_REQUIRED",
            "official_bet_authorized": False,
            "independent_research_status": "OPEN_FOR_ANALYST_REVIEW",
            "model_screen_result": "NOT_EVALUABLE_NO_MARKET",
            "market_actionability": "NO_EXECUTABLE_PRICE_OBSERVED",
            "hard_gate_status": "BLOCKED_NO_EXECUTABLE_PRICE",
            "human_analyst_review_required": True,
            "human_analyst_decision_allowed_after_hard_gates": False,
            "blocker_count": 1,
            "decision_blockers": "No current provider-captured sportsbook quote; obtain a fresh executable price before evaluating EV.",
            "research_status": "NOT_REVIEWED",
            "availability_status": "UNVERIFIED_NOT_ALL_CLEAR",
            "v1_margin": proj.get("projected_margin_home"),
            "v2_margin": proj.get("v2_projected_margin_home"),
            "v1_total": proj.get("projected_total"),
            "v2_total": proj.get("v2_projected_total"),
            "v2_is_diagnostic_only": True,
        })
        if pair:
            represented_pairs.add(pair)
            represented_unordered_pairs.add(frozenset(pair))
        if game_id:
            represented_ids.add(game_id)

    # Candidate tier is the discovery funnel; official authorization remains
    # separately fail-closed pending calibration and required evidence.
    tier_priority = {
        "DISAGREEMENT_REVIEW": 0, "B_TIER_RESEARCH": 1,
        "WATCHLIST_REPRICE_REQUIRED": 2, "RESEARCH_ONLY_NO_MARKET_PRICE": 3,
        "WATCHLIST_NO_MARKET_QUOTE": 3, "WATCHLIST_LOW_EDGE": 4,
        "MODEL_SCREEN_PASS_RESEARCH_REMAINS_OPEN": 5, "PASS": 6,
    }
    priority = {"DISAGREEMENT_REVIEW": 0, "RESEARCH_PRIORITY": 1,
                "LOW_EDGE_WATCH": 2, "PASS_MODEL_SCREEN": 3, "NO_MARKET_PRICE": 4}
    output.sort(key=lambda row: (
        tier_priority.get(row.get("candidate_tier"), 9),
        priority.get(row["screen_status"], 9),
        -(row["raw_model_ev_per_unit"] if row["raw_model_ev_per_unit"] is not None else -999),
        row["date"] or "", row["home_team"] or "",
    ))
    for index, row in enumerate(output, start=1):
        row["research_queue_rank"] = index
    return output

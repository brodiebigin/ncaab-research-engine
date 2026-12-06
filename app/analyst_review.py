"""Human analyst review intake and explicit recommendation publication.

The queue never infers a handicap. Blank fields mean NOT REVIEWED. Explicitly
approved rows are converted to immutable recommendation events only when their
exact executable price provenance is complete.
"""
from hashlib import sha256
import json

from .recommendation_ledger import validate_recommendation_event


REVIEW_FIELDS = [
    "availability_status_and_sources",
    "expected_rotation_and_role_impact",
    "offensive_matchup_thesis",
    "defensive_matchup_thesis",
    "pace_and_possessions_thesis",
    "shot_profile_and_rim_three_point_matchup",
    "rebounding_and_turnover_matchup",
    "comparable_games_and_transferable_traits",
    "coaching_and_tactical_interaction",
    "schedule_venue_and_situational_context",
    "strongest_countercase",
    "invalidation_conditions",
    "preferred_market_and_exact_side_line",
    "verified_book_and_current_odds",
    "maximum_playable_price",
    "confidence_and_reason",
    "final_decision",
    "source_urls",
    "source_timestamps_utc",
    "analyst",
    # Structured publication fields. Free-text narrative fields above remain
    # useful context but are never parsed to manufacture an executable price.
    "decision_timestamp_utc",
    "recommendation_purpose",
    "recommendation_bucket",
    "market",
    "period",
    "side",
    "line",
    "line_convention",
    "book",
    "odds",
    "odds_format",
    "quote_timestamp_utc",
    "model_version",
    "model_probability",
    "probability_status",
    "break_even_probability",
    "estimated_ev_per_unit",
    "rank",
    "stake_units",
]


def _review_key(row):
    candidate_id = str(row.get("candidate_id") or "").strip()
    if candidate_id:
        return ("candidate_id", candidate_id)
    game_id = str(row.get("game_id") or "").strip()
    if game_id:
        return ("game_id", game_id)
    return (
        "matchup",
        str(row.get("date") or ""),
        str(row.get("home_team") or "").strip().casefold(),
        str(row.get("away_team") or "").strip().casefold(),
    )


def build_analyst_review_queue(investigative_rows, candidate_pool=None):
    """Return game-level intake plus one editable row per quoted market candidate."""
    output = []
    seen = set()
    for game in investigative_rows or []:
        row = {
            "game_id": game.get("game_id", ""),
            "date": game.get("date", ""),
            "tip_time": game.get("tip_time", ""),
            "home_team": game.get("home_team", ""),
            "away_team": game.get("away_team", ""),
            "venue": game.get("venue", ""),
            "neutral_site": game.get("neutral_site", ""),
            "review_status": "NOT_REVIEWED",
        }
        key = _review_key(row)
        if key in seen:
            continue
        seen.add(key)
        row.update({field: "" for field in REVIEW_FIELDS})
        row["candidate_id"] = ""
        output.append(row)

    # Seed quote-level review rows from the model candidate pool. These are
    # intake records only: no final_decision is set and no ledger event is
    # created until a human explicitly classifies the row.
    for candidate in (candidate_pool or {}).get("all_markets", []):
        identity = "|".join(str(candidate.get(key) or "") for key in (
            "game_id", "model_version", "market", "period", "side", "line",
            "book", "odds", "odds_format", "quote_timestamp",
        ))
        candidate_id = "candidate-" + sha256(identity.encode()).hexdigest()[:24]
        row = {
            "candidate_id": candidate_id,
            "game_id": candidate.get("game_id", ""),
            "date": candidate.get("date", ""),
            "tip_time": "",
            "home_team": candidate.get("home_team", ""),
            "away_team": candidate.get("away_team", ""),
            "venue": "",
            "neutral_site": "",
            "review_status": "NOT_REVIEWED",
            "market": candidate.get("market", ""),
            "period": candidate.get("period", ""),
            "side": candidate.get("side", ""),
            "line": candidate.get("line", ""),
            "book": candidate.get("book", ""),
            "odds": candidate.get("odds", ""),
            "odds_format": candidate.get("odds_format", ""),
            "quote_timestamp_utc": candidate.get("quote_timestamp", ""),
            "model_version": candidate.get("model_version", ""),
            "model_probability": candidate.get("model_probability", ""),
            "probability_status": candidate.get("probability_status", "UNCALIBRATED"),
        }
        row.update({field: "" for field in REVIEW_FIELDS if field not in row})
        output.append(row)
    return output


def merge_analyst_review_queue(generated_rows, existing_rows):
    """Preserve human work and retain reviewed quotes that leave the live pool.

    A changed book price or provider timestamp intentionally creates a new
    candidate ID. The old reviewed quote remains visible as historical context
    instead of disappearing when the current candidate pool is refreshed.
    Unreviewed stale rows are discarded to prevent unbounded queue growth.
    """
    previous = {_review_key(row): row for row in (existing_rows or [])}
    merged = []
    current_keys = set()
    for generated in generated_rows or []:
        row = dict(generated)
        key = _review_key(row)
        current_keys.add(key)
        old = previous.get(key, {})
        for field in REVIEW_FIELDS + ["review_status", "candidate_id"]:
            if old.get(field) not in (None, ""):
                row[field] = old[field]
        row["candidate_refresh_status"] = "CURRENT"
        merged.append(row)

    for key, old in previous.items():
        if key in current_keys or not old.get("candidate_id"):
            continue
        reviewed = (
            str(old.get("final_decision") or "").strip()
            or str(old.get("review_status") or "").upper() not in ("", "NOT_REVIEWED")
            or any(str(old.get(field) or "").strip() for field in (
                "offensive_matchup_thesis", "defensive_matchup_thesis",
                "strongest_countercase", "invalidation_conditions",
                "confidence_and_reason", "source_urls",
            ))
        )
        if not reviewed:
            continue
        archived = dict(old)
        archived["candidate_refresh_status"] = "NOT_IN_LATEST_CANDIDATE_POOL"
        merged.append(archived)
    return merged


def build_review_recommendation_events(review_rows):
    """Convert only explicit, structured analyst decisions into ledger events.

    Returns (events, issues). Unreviewed rows and ambiguous free-text decisions
    are ignored. Incomplete executable approvals are reported, never guessed.
    """
    from datetime import datetime, timezone

    decision_map = {
        "OFFICIAL": ("straight_bet", "official"),
        "OFFICIAL_PICK": ("straight_bet", "official"),
        "B_TIER": ("straight_bet", "b_tier"),
        "B_TIER_RESEARCH": ("straight_bet", "b_tier"),
        # Candidate-purpose decisions are research classifications by default.
        # They must not silently become official wagers or model-only picks.
        "LIKELY_WINNER": ("likely_winner", "research"),
        "PARLAY_LEG": ("parlay_leg", "research"),
        "UNDERDOG": ("underdog", "research"),
        "TOTAL": ("total", "research"),
        "FIRST_HALF": ("first_half", "research"),
        "STRAIGHT_BET_RESEARCH": ("straight_bet", "research"),
        "RESEARCH": ("other", "research"),
        "RESEARCH_ONLY": ("other", "research"),
        "PASS": ("pass", "pass"),
        "NO_BET": ("pass", "pass"),
    }
    events, issues = [], []
    for index, row in enumerate(review_rows or [], start=1):
        decision = str(row.get("final_decision") or "").strip().upper().replace(" ", "_").replace("-", "_")
        if decision not in decision_map:
            continue
        purpose, bucket = decision_map[decision]
        purpose = str(row.get("recommendation_purpose") or purpose).strip().lower()
        allowed_purposes = {"likely_winner", "straight_bet", "parlay_leg", "underdog",
                            "total", "first_half", "pass", "other"}
        if purpose not in allowed_purposes:
            issues.append({"row": index, "game_id": row.get("game_id"),
                           "issue": f"Unsupported recommendation_purpose: {purpose}"})
            continue
        supplied_bucket = str(row.get("recommendation_bucket") or "").strip().lower()
        if supplied_bucket and supplied_bucket != bucket:
            issues.append({"row": index, "game_id": row.get("game_id"),
                           "issue": f"recommendation_bucket conflicts with final_decision; expected {bucket}"})
            continue
        if decision in {"PASS", "NO_BET"}:
            purpose, bucket = "pass", "pass"
        recorded_at = str(row.get("decision_timestamp_utc") or "").strip()
        if not recorded_at:
            issues.append({"row": index, "game_id": row.get("game_id"), "issue": "Explicit decision requires decision_timestamp_utc"})
            continue
        game_date = str(row.get("date") or "").strip()
        game_id = str(row.get("game_id") or "").strip()
        if not game_date or not game_id:
            issues.append({"row": index, "game_id": game_id, "issue": "Explicit decision requires game date and stable game_id"})
            continue
        event = {
            "event_type": "recommendation",
            "recorded_at_utc": recorded_at,
            "game_date": game_date,
            "game_id": game_id,
            "away_team": row.get("away_team", ""),
            "home_team": row.get("home_team", ""),
            "purpose": purpose,
            "bucket": bucket,
            "market": row.get("market", ""),
            "period": row.get("period", ""),
            "side": row.get("side", ""),
            "line": row.get("line", ""),
            "line_convention": row.get("line_convention", ""),
            "book": row.get("book", ""),
            "odds": row.get("odds", ""),
            "odds_format": row.get("odds_format", ""),
            "quote_timestamp_utc": row.get("quote_timestamp_utc", ""),
            "model_version": row.get("model_version", ""),
            "model_probability": row.get("model_probability", ""),
            "probability_status": row.get("probability_status") or "UNCALIBRATED",
            "break_even_probability": row.get("break_even_probability", ""),
            "estimated_ev_per_unit": row.get("estimated_ev_per_unit", ""),
            "confidence": row.get("confidence_and_reason", ""),
            "rank": row.get("rank", ""),
            "stake_units": row.get("stake_units", ""),
            "placed_by_user": False,
            "thesis": row.get("offensive_matchup_thesis", ""),
            "countercase": row.get("strongest_countercase", ""),
            "invalidation_conditions": row.get("invalidation_conditions", ""),
            "source_urls": row.get("source_urls", ""),
            "notes": "Published from explicit human analyst review queue; no model-only authorization.",
        }
        # Stable identity for the recommendation and immutable content-addressed
        # event identity. A changed price/decision timestamp becomes a new event.
        rec_key = "|".join(str(event.get(k) or "") for k in (
            "game_id", "purpose", "market", "period", "side"
        ))
        event["recommendation_id"] = "review-" + sha256(rec_key.encode()).hexdigest()[:20]
        canonical = json.dumps(event, sort_keys=True, default=str)
        event["event_id"] = "review-event-" + sha256(canonical.encode()).hexdigest()[:24]
        if purpose != "pass":
            missing = [key for key in ("period", "side", "market", "book", "odds", "odds_format", "quote_timestamp_utc")
                       if not str(event.get(key) or "").strip()]
            if event.get("market") in {"spread", "total", "team_total_home", "team_total_away"} and not str(event.get("line") or "").strip():
                missing.append("line")
            if missing:
                issues.append({"row": index, "game_id": game_id,
                               "issue": "Approved executable recommendation missing: " + ", ".join(missing)})
                continue
        try:
            events.append(validate_recommendation_event(event))
        except ValueError as exc:
            issues.append({"row": index, "game_id": game_id, "issue": str(exc)})
    return events, issues

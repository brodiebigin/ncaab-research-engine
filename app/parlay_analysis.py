"""Transparent parlay arithmetic with explicit dependence assumptions.

This module does not select bets. It reports payout math and refuses to present
an independence product as a calibrated joint probability.
"""
import math


def _decimal_odds(odds, odds_format):
    try:
        price = float(odds)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(price):
        return None
    fmt = str(odds_format or "american").lower()
    if fmt == "decimal":
        return price if price > 1.0 else None
    if fmt == "american":
        if price > 0:
            return 1.0 + price / 100.0
        if price < 0:
            return 1.0 + 100.0 / abs(price)
    return None


def evaluate_parlay(legs, joint_probability=None):
    """Calculate combined payout and probability diagnostics for a proposed ticket.

    Without a supplied joint probability, the product of leg probabilities is
    shown only as an independence-assumption estimate, and only when game IDs
    are all present and distinct. Same-game combinations are not multiplied.
    """
    legs = [dict(leg) for leg in (legs or [])]
    if len(legs) < 2:
        raise ValueError("A parlay requires at least two legs")

    decimals = []
    for leg in legs:
        decimal = _decimal_odds(leg.get("odds"), leg.get("odds_format"))
        if decimal is None:
            raise ValueError("Every leg requires valid American or decimal odds")
        decimals.append(decimal)

    combined_decimal = math.prod(decimals)
    break_even = 1.0 / combined_decimal
    game_ids = [str(leg.get("game_id") or "").strip() for leg in legs]
    same_game = any(not game_id for game_id in game_ids) or len(set(game_ids)) != len(game_ids)

    supplied = None
    if joint_probability is not None:
        supplied = float(joint_probability)
        if not math.isfinite(supplied) or not 0.0 <= supplied <= 1.0:
            raise ValueError("joint_probability must be between 0 and 1")

    independent = None
    if not same_game:
        probabilities = []
        for leg in legs:
            try:
                probability = float(leg.get("model_probability"))
            except (TypeError, ValueError):
                probability = None
            if probability is None or not math.isfinite(probability) or not 0 <= probability <= 1:
                probabilities = []
                break
            probabilities.append(probability)
        if probabilities:
            independent = math.prod(probabilities)

    used_probability = supplied if supplied is not None else independent
    ev = None
    if used_probability is not None:
        ev = used_probability * (combined_decimal - 1.0) - (1.0 - used_probability)

    return {
        "leg_count": len(legs),
        "legs": legs,
        "combined_decimal_odds": round(combined_decimal, 6),
        "combined_american_odds": (
            round((combined_decimal - 1.0) * 100.0, 1)
            if combined_decimal >= 2.0
            else round(-100.0 / (combined_decimal - 1.0), 1)
        ),
        "one_unit_total_return": round(combined_decimal, 6),
        "one_unit_profit_if_won": round(combined_decimal - 1.0, 6),
        "break_even_joint_probability": round(break_even, 6),
        "same_game_or_unknown_game_correlation": same_game,
        "independence_probability_estimate": round(independent, 6) if independent is not None else None,
        "supplied_joint_probability": round(supplied, 6) if supplied is not None else None,
        "probability_used_for_ev": round(used_probability, 6) if used_probability is not None else None,
        "probability_basis": (
            "SUPPLIED_JOINT_PROBABILITY" if supplied is not None
            else "INDEPENDENCE_ASSUMPTION_ONLY" if independent is not None
            else "UNAVAILABLE_DEPENDENCE_NOT_MODELED"
        ),
        "estimated_ev_per_unit": round(ev, 6) if ev is not None else None,
        "ev_status": (
            "ASSUMPTION_ONLY_NOT_CALIBRATED"
            if supplied is None and independent is not None
            else "JOINT_PROBABILITY_INPUT_NOT_INDEPENDENTLY_VALIDATED"
            if supplied is not None
            else "NOT_ESTIMABLE"
        ),
        "not_a_bet_instruction": True,
    }



def build_two_leg_parlay_candidates(candidate_pool, limit=12, max_source_games=8):
    """Build payout-only two-game combinations from the V1 likely-winner list.

    The independence product is explicitly uncalibrated and is never treated as
    a verified joint probability, official pick, or staking recommendation.
    One most-likely V1 moneyline outcome is retained per game to avoid combining
    both sides of a matchup or mixing model versions.
    """
    from itertools import combinations

    source = (candidate_pool or {}).get("likely_winners", [])
    by_game = {}
    for row in source:
        if str(row.get("model_version") or "") != "original_baseline_v1":
            continue
        game_id = str(row.get("game_id") or "").strip()
        probability = row.get("model_probability")
        price = _decimal_odds(row.get("odds"), row.get("odds_format"))
        try:
            probability = float(probability)
        except (TypeError, ValueError):
            continue
        if not game_id or price is None or not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            continue
        current = by_game.get(game_id)
        if current is None or probability > float(current["model_probability"]):
            by_game[game_id] = dict(row)
    ranked = sorted(
        by_game.values(),
        key=lambda row: float(row["model_probability"]),
        reverse=True,
    )[:max(2, int(max_source_games))]
    output = []
    for first, second in combinations(ranked, 2):
        result = evaluate_parlay([first, second])
        output.append({
            "leg_1": first.get("matchup", ""),
            "leg_1_selection": f"{first.get('side')} {first.get('market')}",
            "leg_1_odds": first.get("odds"),
            "leg_1_book": first.get("book"),
            "leg_1_model_probability": first.get("model_probability"),
            "leg_2": second.get("matchup", ""),
            "leg_2_selection": f"{second.get('side')} {second.get('market')}",
            "leg_2_odds": second.get("odds"),
            "leg_2_book": second.get("book"),
            "leg_2_model_probability": second.get("model_probability"),
            "combined_american_odds": result["combined_american_odds"],
            "combined_decimal_odds": result["combined_decimal_odds"],
            "break_even_joint_probability": result["break_even_joint_probability"],
            "independence_probability_estimate": result["independence_probability_estimate"],
            "raw_assumption_ev_per_unit": result["estimated_ev_per_unit"],
            "probability_basis": result["probability_basis"],
            "ev_status": result["ev_status"],
            "not_a_bet_instruction": True,
        })
    output.sort(
        key=lambda row: (
            row["independence_probability_estimate"] is not None,
            row["independence_probability_estimate"] or -1,
        ),
        reverse=True,
    )
    return output[:max(0, int(limit))]

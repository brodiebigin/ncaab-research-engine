"""Research-aware shortlist ranking for event-scoped alternate-line price discovery.

This ranks which games receive scarce alternate-market API requests. It is not a
betting score, does not create model probabilities, and does not authorize picks.
"""
from models.projection import _norm_team


def rank_alternate_candidates(evaluations, projections, investigative_rows=None,
                               max_candidates=20):
    """Rank distinct pregame matchups using model signals plus independent evidence coverage.

    The evidence bonus rewards games where more verified context is available
    (player-profile-linked alerts, comparable-opponent samples, Four Factors,
    venue/travel context). It does not imply that the evidence favors either
    team. The request cap remains explicit to protect provider quota.
    """
    research_by_pair = {}
    for row in investigative_rows or []:
        pair = frozenset((_norm_team(row.get("home_team", "")),
                          _norm_team(row.get("away_team", ""))))
        if len(pair) == 2:
            research_by_pair[pair] = row

    ranked = {}
    for item in evaluations or []:
        pair = frozenset((_norm_team(item.get("home_team", "")),
                          _norm_team(item.get("away_team", ""))))
        if len(pair) != 2:
            continue
        try:
            ev = float(item.get("expected_value_per_unit"))
        except (TypeError, ValueError):
            ev = -1.0
        try:
            gap = abs(float(item.get("model_market_gap_points")))
        except (TypeError, ValueError):
            gap = 0.0
        score = max(ev, 0.0) * 100.0 + gap
        candidate = {"score": score, "home_team": item.get("home_team"),
                     "away_team": item.get("away_team")}
        if pair not in ranked or score > ranked[pair]["score"]:
            ranked[pair] = candidate

    for projection in projections or []:
        if not projection.get("pregame_eligible"):
            continue
        pair = frozenset((_norm_team(projection.get("home_team", "")),
                          _norm_team(projection.get("away_team", ""))))
        if len(pair) != 2:
            continue
        margin_gap = abs(float(projection.get("v2_projected_margin_home") or 0) -
                         float(projection.get("projected_margin_home") or 0))
        total_gap = abs(float(projection.get("v2_projected_total") or 0) -
                        float(projection.get("projected_total") or 0))
        base_score = margin_gap + 0.5 * total_gap
        research = research_by_pair.get(pair, {})
        comparable_games = min(5, int(
            research.get("home_vs_opponents_similar_to_away_style_count") or 0
        )) + min(5, int(
            research.get("away_vs_opponents_similar_to_home_style_count") or 0
        ))
        alert_profiles = int(research.get("availability_alert_player_profile_matches") or 0)
        alert_count = int(research.get("availability_alert_count") or 0)
        factor_available = str(research.get("four_factors_source") or "").upper() not in (
            "", "NOT_AVAILABLE", "NONE"
        )
        travel_available = any(
            research.get(key) is not None
            for key in ("home_to_venue_distance_miles", "away_to_venue_distance_miles")
        )
        coverage_bonus = (
            min(alert_profiles, 2) * 1.5
            + min(alert_count, 2) * 0.5
            + comparable_games * 0.2
            + (0.5 if factor_available else 0.0)
            + (0.25 if travel_available else 0.0)
        )
        score = base_score + coverage_bonus
        if pair not in ranked:
            ranked[pair] = {"score": score, "home_team": projection.get("home_team"),
                            "away_team": projection.get("away_team")}
        else:
            ranked[pair]["score"] += base_score + coverage_bonus

    ordered = sorted(ranked.values(), key=lambda item: item["score"], reverse=True)
    try:
        limit = max(0, int(max_candidates))
    except (TypeError, ValueError):
        limit = 20
    return ordered[:limit]

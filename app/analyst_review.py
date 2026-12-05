"""Human analyst review intake; creates an explicit, blank review row per scheduled game.

The queue never infers a handicap or changes model outputs. Empty fields mean
not reviewed, not neutral. Analysts must enter source URLs and timestamps.
"""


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
]


def build_analyst_review_queue(investigative_rows):
    """Return one unreviewed analyst intake row per scheduled game."""
    output = []
    seen = set()
    for game in investigative_rows or []:
        game_id = str(game.get("game_id") or "").strip()
        matchup = (
            str(game.get("date") or ""),
            str(game.get("home_team") or "").strip().casefold(),
            str(game.get("away_team") or "").strip().casefold(),
        )
        key = game_id or matchup
        if key in seen:
            continue
        seen.add(key)
        row = {
            "game_id": game_id,
            "date": game.get("date", ""),
            "tip_time": game.get("tip_time", ""),
            "home_team": game.get("home_team", ""),
            "away_team": game.get("away_team", ""),
            "venue": game.get("venue", ""),
            "neutral_site": game.get("neutral_site", ""),
            "review_status": "NOT_REVIEWED",
        }
        row.update({field: "" for field in REVIEW_FIELDS})
        output.append(row)
    return output

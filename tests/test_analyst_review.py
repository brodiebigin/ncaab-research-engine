import unittest

from app.analyst_review import (
    build_analyst_review_queue,
    merge_analyst_review_queue,
    build_review_recommendation_events,
)


class AnalystReviewPublicationTests(unittest.TestCase):
    def test_queue_refresh_preserves_existing_human_review_fields(self):
        generated = build_analyst_review_queue([{
            "game_id": "g1", "date": "2026-12-06",
            "home_team": "Home", "away_team": "Away",
        }])
        previous = [{
            **generated[0],
            "review_status": "REVIEWED",
            "offensive_matchup_thesis": "Home has a clear rim-pressure edge",
            "final_decision": "OFFICIAL",
            "odds": "-110",
        }]
        refreshed = merge_analyst_review_queue(generated, previous)
        self.assertEqual(len(refreshed), 1)
        self.assertEqual(refreshed[0]["review_status"], "REVIEWED")
        self.assertEqual(refreshed[0]["offensive_matchup_thesis"], "Home has a clear rim-pressure edge")
        self.assertEqual(refreshed[0]["odds"], "-110")

    def test_candidate_pool_seeds_distinct_unreviewed_quote_rows(self):
        games = [{
            "game_id": "g1", "date": "2026-12-06",
            "home_team": "Home", "away_team": "Away",
        }]
        pool = {"all_markets": [
            {
                "game_id": "g1", "date": "2026-12-06",
                "home_team": "Home", "away_team": "Away",
                "model_version": "v2", "market": "moneyline",
                "period": "full_game", "side": "home", "line": "",
                "book": "Book A", "odds": "-180", "odds_format": "american",
                "quote_timestamp": "2026-12-06T16:59:00Z",
                "model_probability": 0.72, "probability_status": "UNCALIBRATED",
            },
            {
                "game_id": "g1", "date": "2026-12-06",
                "home_team": "Home", "away_team": "Away",
                "model_version": "v2", "market": "spread",
                "period": "full_game", "side": "home", "line": "-4.5",
                "book": "Book B", "odds": "-110", "odds_format": "american",
                "quote_timestamp": "2026-12-06T16:58:00Z",
                "model_probability": 0.54, "probability_status": "UNCALIBRATED",
            },
        ]}
        queue = build_analyst_review_queue(games, pool)
        self.assertEqual(len(queue), 3)  # one game intake plus two quote rows
        candidates = [row for row in queue if row.get("candidate_id")]
        self.assertEqual(len({row["candidate_id"] for row in candidates}), 2)
        self.assertTrue(all(row["final_decision"] == "" for row in candidates))
        self.assertTrue(all(row["review_status"] == "NOT_REVIEWED" for row in candidates))
        self.assertEqual(candidates[0]["probability_status"], "UNCALIBRATED")

    def test_candidate_review_fields_survive_refresh_and_publish_only_after_human_decision(self):
        game = [{"game_id": "g1", "date": "2026-12-06",
                 "home_team": "Home", "away_team": "Away"}]
        pool = {"all_markets": [{
            "game_id": "g1", "date": "2026-12-06",
            "home_team": "Home", "away_team": "Away",
            "model_version": "v2", "market": "moneyline",
            "period": "full_game", "side": "home",
            "book": "Book A", "odds": "-180", "odds_format": "american",
            "quote_timestamp": "2026-12-06T16:59:00Z",
            "model_probability": 0.72, "probability_status": "UNCALIBRATED",
        }]}
        first = build_analyst_review_queue(game, pool)
        candidate = next(row for row in first if row.get("candidate_id"))
        candidate.update({
            "final_decision": "LIKELY_WINNER",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "review_status": "REVIEWED",
        })
        refreshed = merge_analyst_review_queue(build_analyst_review_queue(game, pool), first)
        retained = next(row for row in refreshed if row.get("candidate_id"))
        self.assertEqual(retained["final_decision"], "LIKELY_WINNER")
        events, issues = build_review_recommendation_events(refreshed)
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["purpose"], "likely_winner")
        self.assertEqual(events[0]["bucket"], "research")
        self.assertEqual(events[0]["book"], "Book A")

    def test_reviewed_quote_is_retained_when_price_or_timestamp_changes(self):
        game = [{"game_id": "g1", "date": "2026-12-06",
                 "home_team": "Home", "away_team": "Away"}]
        def pool(price, timestamp):
            return {"all_markets": [{
                "game_id": "g1", "date": "2026-12-06",
                "home_team": "Home", "away_team": "Away",
                "model_version": "v2", "market": "moneyline",
                "period": "full_game", "side": "home",
                "book": "Book A", "odds": price, "odds_format": "american",
                "quote_timestamp": timestamp,
                "model_probability": 0.72, "probability_status": "UNCALIBRATED",
            }]}
        first = build_analyst_review_queue(game, pool("-180", "2026-12-06T16:59:00Z"))
        reviewed = next(row for row in first if row.get("candidate_id"))
        reviewed.update({
            "final_decision": "LIKELY_WINNER",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "review_status": "REVIEWED",
            "offensive_matchup_thesis": "Home creates a clear matchup edge",
        })
        refreshed = build_analyst_review_queue(game, pool("-200", "2026-12-06T17:10:00Z"))
        merged = merge_analyst_review_queue(refreshed, first)
        self.assertEqual(len([r for r in merged if r.get("candidate_id")]), 2)
        old_quote = next(r for r in merged if r.get("odds") == "-180")
        new_quote = next(r for r in merged if r.get("odds") == "-200")
        self.assertEqual(old_quote["candidate_refresh_status"], "NOT_IN_LATEST_CANDIDATE_POOL")
        self.assertEqual(old_quote["final_decision"], "LIKELY_WINNER")
        self.assertEqual(old_quote["quote_timestamp_utc"], "2026-12-06T16:59:00Z")
        self.assertEqual(new_quote["candidate_refresh_status"], "CURRENT")
        self.assertEqual(new_quote["final_decision"], "")

    def test_unreviewed_stale_candidate_is_not_retained(self):
        game = [{"game_id": "g1", "date": "2026-12-06",
                 "home_team": "Home", "away_team": "Away"}]
        pool = {"all_markets": [{
            "game_id": "g1", "date": "2026-12-06",
            "home_team": "Home", "away_team": "Away",
            "model_version": "v2", "market": "moneyline",
            "period": "full_game", "side": "home",
            "book": "Book A", "odds": "-180", "odds_format": "american",
            "quote_timestamp": "2026-12-06T16:59:00Z",
            "model_probability": 0.72, "probability_status": "UNCALIBRATED",
        }]}
        first = build_analyst_review_queue(game, pool)
        refreshed = build_analyst_review_queue(game, {"all_markets": []})
        merged = merge_analyst_review_queue(refreshed, first)
        self.assertFalse(any(row.get("candidate_id") for row in merged))

    def test_unreviewed_and_free_text_rows_do_not_create_events(self):
        rows = [
            {"game_id": "g1", "date": "2026-12-06", "final_decision": ""},
            {"game_id": "g2", "date": "2026-12-06",
             "final_decision": "I like the home team -110"},
        ]
        events, issues = build_review_recommendation_events(rows)
        self.assertEqual(events, [])
        self.assertEqual(issues, [])

    def test_explicit_official_pick_requires_and_records_exact_price(self):
        row = {
            "game_id": "g1", "date": "2026-12-06",
            "home_team": "Home", "away_team": "Away",
            "final_decision": "OFFICIAL",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "market": "spread", "period": "full_game", "side": "home",
            "line": "-3.5", "line_convention": "selected_side",
            "book": "Book A", "odds": "-110", "odds_format": "american",
            "quote_timestamp_utc": "2026-12-06T16:59:00Z",
            "probability_status": "UNCALIBRATED",
            "offensive_matchup_thesis": "Home attacks the rim effectively",
            "strongest_countercase": "Away has strong defensive rebounding",
        }
        events, issues = build_review_recommendation_events([row])
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["bucket"], "official")
        self.assertEqual(events[0]["purpose"], "straight_bet")
        self.assertEqual(events[0]["odds"], "-110")
        self.assertEqual(events[0]["quote_timestamp_utc"], "2026-12-06T16:59:00Z")
        self.assertEqual(events[0]["probability_status"], "UNCALIBRATED")

    def test_explicit_approval_without_price_is_not_published(self):
        row = {
            "game_id": "g1", "date": "2026-12-06",
            "final_decision": "B_TIER",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
        }
        events, issues = build_review_recommendation_events([row])
        self.assertEqual(events, [])
        self.assertEqual(len(issues), 1)
        self.assertIn("market", issues[0]["issue"])

    def test_likely_winner_and_parlay_leg_are_distinct_research_purposes(self):
        base = {
            "date": "2026-12-06",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "market": "moneyline", "period": "full_game", "side": "home",
            "book": "Book A", "odds": "-250", "odds_format": "american",
            "quote_timestamp_utc": "2026-12-06T16:59:00Z",
        }
        rows = [
            {**base, "game_id": "winner-game", "final_decision": "LIKELY_WINNER"},
            {**base, "game_id": "parlay-game", "final_decision": "PARLAY_LEG"},
        ]
        events, issues = build_review_recommendation_events(rows)
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 2)
        by_game = {event["game_id"]: event for event in events}
        self.assertEqual(by_game["winner-game"]["purpose"], "likely_winner")
        self.assertEqual(by_game["parlay-game"]["purpose"], "parlay_leg")
        self.assertEqual(by_game["winner-game"]["bucket"], "research")
        self.assertEqual(by_game["parlay-game"]["bucket"], "research")

    def test_official_decision_can_be_classified_as_likely_winner(self):
        row = {
            "game_id": "g-official", "date": "2026-12-06",
            "final_decision": "OFFICIAL",
            "recommendation_purpose": "likely_winner",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "market": "moneyline", "period": "full_game", "side": "home",
            "book": "Book A", "odds": "-180", "odds_format": "american",
            "quote_timestamp_utc": "2026-12-06T16:59:00Z",
        }
        events, issues = build_review_recommendation_events([row])
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["bucket"], "official")
        self.assertEqual(events[0]["purpose"], "likely_winner")

    def test_unsupported_explicit_purpose_is_rejected(self):
        row = {
            "game_id": "g-bad", "date": "2026-12-06",
            "final_decision": "OFFICIAL",
            "recommendation_purpose": "guaranteed_lock",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
            "market": "moneyline", "period": "full_game", "side": "home",
            "book": "Book A", "odds": "-180", "odds_format": "american",
            "quote_timestamp_utc": "2026-12-06T16:59:00Z",
        }
        events, issues = build_review_recommendation_events([row])
        self.assertEqual(events, [])
        self.assertEqual(len(issues), 1)
        self.assertIn("Unsupported recommendation_purpose", issues[0]["issue"])

    def test_pass_is_recorded_without_fabricated_price(self):
        row = {
            "game_id": "g1", "date": "2026-12-06",
            "final_decision": "PASS",
            "decision_timestamp_utc": "2026-12-06T17:00:00Z",
        }
        events, issues = build_review_recommendation_events([row])
        self.assertEqual(issues, [])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["purpose"], "pass")
        self.assertEqual(events[0]["bucket"], "pass")
        self.assertEqual(events[0]["market"], "")


if __name__ == "__main__":
    unittest.main()

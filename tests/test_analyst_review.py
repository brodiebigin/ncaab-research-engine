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

import unittest

from app.candidate_pool import build_candidate_pool


class CandidatePoolTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"game_id": "g1", "home_team": "Favorite", "away_team": "Dog",
             "model_version": "original_baseline_v1", "market": "moneyline",
             "period": "ft", "side": "home", "odds": "-500", "odds_format": "american",
             "captured_at": "2026-12-06T16:00:00Z", "model_probability": 0.78,
             "expected_value_per_unit": -0.08, "classification": "pass"},
            {"game_id": "g1", "home_team": "Favorite", "away_team": "Dog",
             "model_version": "original_baseline_v1", "market": "moneyline",
             "period": "ft", "side": "away", "odds": "+380", "odds_format": "american",
             "captured_at": "2026-12-06T16:00:00Z", "model_probability": 0.22,
             "expected_value_per_unit": -0.16},
            {"game_id": "g2", "home_team": "A", "away_team": "B",
             "model_version": "original_baseline_v1", "market": "total",
             "period": "h1", "side": "over", "line": 67.5, "odds": "-110",
             "model_probability": 0.51, "expected_value_per_unit": 0.04},
        ]

    def test_short_price_favorite_remains_likely_winner_and_parlay_leg(self):
        pool = build_candidate_pool(self.rows)
        self.assertEqual(pool["likely_winners"][0]["side"], "home")
        self.assertEqual(pool["parlay_legs"][0]["odds"], "-500")
        self.assertEqual(pool["parlay_legs"][0]["probability_status"], "UNCALIBRATED")

    def test_negative_ev_does_not_remove_winner_or_parlay_candidate(self):
        pool = build_candidate_pool(self.rows)
        self.assertEqual(len(pool["likely_winners"]), 2)
        self.assertEqual(len(pool["parlay_legs"]), 2)
        self.assertEqual(pool["straight_bets"][0]["raw_ev_per_unit"], 0.04)

    def test_underdogs_totals_and_first_half_are_separate(self):
        pool = build_candidate_pool(self.rows)
        self.assertEqual(len(pool["underdogs"]), 1)
        self.assertEqual(pool["underdogs"][0]["side"], "away")
        self.assertEqual(len(pool["totals"]), 1)
        self.assertEqual(len(pool["first_half"]), 1)

    def test_all_market_rows_are_retained_without_price_threshold(self):
        pool = build_candidate_pool(self.rows)
        self.assertEqual(len(pool["all_markets"]), 3)
        self.assertTrue(all(row["not_a_bet_instruction"] for row in pool["all_markets"]))

    def test_exact_duplicate_quote_is_deduplicated(self):
        pool = build_candidate_pool(self.rows + [dict(self.rows[0])])
        self.assertEqual(len(pool["all_markets"]), 3)


if __name__ == "__main__":
    unittest.main()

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

    def test_extreme_moneyline_remains_winner_but_not_straight_bet_candidate(self):
        extreme = dict(
            self.rows[0], odds="-5000", model_probability=0.99,
            expected_value_per_unit=-0.01,
        )
        borderline = dict(
            self.rows[0], game_id="borderline", odds="-1000",
            model_probability=0.90, expected_value_per_unit=0.01,
        )
        pool = build_candidate_pool([extreme, borderline])
        self.assertEqual(len(pool["likely_winners"]), 2)
        self.assertEqual(len(pool["extreme_price_moneylines"]), 1)
        self.assertEqual(pool["extreme_price_moneylines"][0]["odds"], "-5000")
        self.assertEqual(len(pool["betting_candidates"]), 1)
        self.assertEqual(pool["betting_candidates"][0]["odds"], "-1000")
        self.assertEqual(
            pool["extreme_price_moneylines"][0]["candidate_purpose"],
            "likely_winner_not_straight_bet",
        )

    def test_betting_candidates_keep_negative_ev_and_rank_by_win_probability(self):
        low_probability = dict(
            self.rows[2], game_id="low", model_probability=0.54,
            expected_value_per_unit=0.20,
        )
        high_probability = dict(
            self.rows[2], game_id="high", model_probability=0.72,
            expected_value_per_unit=-0.05,
        )
        pool = build_candidate_pool([low_probability, high_probability])
        self.assertEqual([x["game_id"] for x in pool["betting_candidates"]], ["high", "low"])
        self.assertEqual(pool["betting_candidates"][0]["price_value_status"], "NONPOSITIVE_RAW_EV")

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

    def test_real_hoopsapi_moneyline_schema_flows_into_winner_pool(self):
        from collectors.hoopsapi import normalize_odds
        from models.projection import grade_market_rows

        game = {
            "game_id": "provider-game-1",
            "start_time": "2026-12-06T20:00:00Z",
            "home": "Favorite",
            "away": "Dog",
            "providers": {"Book A": {"captured_at": "2026-12-06T19:55:00Z"}},
            "periods": {
                "ft": {
                    "Book A": {
                        "moneyline": {"home": 1.25, "away": 4.0}
                    }
                }
            },
        }
        quote_rows = normalize_odds([game])
        evaluations = grade_market_rows(
            {"projected_margin_home": 12.0}, quote_rows
        )
        for row in evaluations:
            row["model_version"] = "original_baseline_v1"

        pool = build_candidate_pool(evaluations)
        self.assertEqual(len(pool["likely_winners"]), 2)
        favorite = next(row for row in pool["likely_winners"] if row["side"] == "home")
        self.assertEqual(favorite["game_id"], "provider-game-1")
        self.assertEqual(favorite["book"], "Book A")
        self.assertEqual(favorite["odds_format"], "decimal")
        self.assertEqual(favorite["quote_timestamp"], "2026-12-06T19:55:00Z")
        self.assertIsNotNone(favorite["model_probability"])
        self.assertEqual(len(pool["parlay_legs"]), 2)

    def test_real_odds_api_h2h_schema_flows_into_winner_pool(self):
        from collectors.the_odds_api import normalize_events
        from models.projection import grade_market_rows

        event = {
            "id": "odds-api-game-1",
            "commence_time": "2026-12-06T20:00:00Z",
            "home_team": "Favorite",
            "away_team": "Dog",
            "bookmakers": [{
                "key": "book_a",
                "title": "Book A",
                "markets": [{
                    "key": "h2h",
                    "last_update": "2026-12-06T19:56:00Z",
                    "outcomes": [
                        {"name": "Favorite", "price": -400},
                        {"name": "Dog", "price": 300},
                    ],
                }],
            }],
        }
        quote_rows = normalize_events([event])
        evaluations = grade_market_rows(
            {"projected_margin_home": 12.0}, quote_rows
        )
        for row in evaluations:
            row["model_version"] = "original_baseline_v1"

        pool = build_candidate_pool(evaluations)
        self.assertEqual(len(pool["likely_winners"]), 2)
        favorite = next(row for row in pool["likely_winners"] if row["side"] == "home")
        self.assertEqual(favorite["game_id"], "odds-api-game-1")
        self.assertEqual(favorite["odds"], -400)
        self.assertEqual(favorite["quote_timestamp"], "2026-12-06T19:56:00+00:00")
        self.assertEqual(favorite["probability_status"], "UNCALIBRATED")

    def test_zero_ev_and_zero_probability_are_sorted_as_real_values(self):
        rows = [
            {"game_id": "zero", "market": "total", "period": "ft",
             "side": "over", "line": 0, "book": "A", "odds": -110,
             "model_probability": 0.0, "expected_value_per_unit": 0.0},
            {"game_id": "positive", "market": "total", "period": "ft",
             "side": "over", "line": 1, "book": "A", "odds": -110,
             "model_probability": 0.6, "expected_value_per_unit": 0.02},
            {"game_id": "missing", "market": "total", "period": "ft",
             "side": "over", "line": 2, "book": "A", "odds": -110,
             "model_probability": None, "expected_value_per_unit": None},
            {"game_id": "dog-zero", "market": "moneyline", "period": "ft",
             "side": "away", "book": "A", "odds": 500,
             "model_probability": 0.0, "expected_value_per_unit": -1.0},
            {"game_id": "dog-half", "market": "moneyline", "period": "ft",
             "side": "away", "book": "A", "odds": 100,
             "model_probability": 0.5, "expected_value_per_unit": 0.0},
        ]
        pool = build_candidate_pool(rows)
        self.assertEqual(pool["straight_bets"][0]["game_id"], "positive")
        self.assertEqual(pool["straight_bets"][1]["game_id"], "zero")
        self.assertEqual(pool["underdogs"][0]["game_id"], "dog-zero")
        self.assertEqual(pool["likely_winners"][0]["game_id"], "dog-half")
        self.assertEqual(pool["parlay_legs"][0]["game_id"], "dog-half")

    def test_winner_rankings_count_unique_outcomes_and_keep_best_book_price(self):
        first = dict(self.rows[0], book="Book A", odds=-500,
                     captured_at="2026-12-06T16:00:00Z")
        second = dict(self.rows[0], book="Book B", odds=-450,
                      captured_at="2026-12-06T16:01:00Z")
        away = dict(self.rows[1], book="Book A")
        pool = build_candidate_pool([first, second, away])
        self.assertEqual(len(pool["likely_winners"]), 2)
        self.assertEqual(len(pool["parlay_legs"]), 2)
        favorite = next(row for row in pool["likely_winners"] if row["side"] == "home")
        self.assertEqual(favorite["book"], "Book B")
        self.assertEqual(favorite["odds"], -450)
        self.assertEqual(len(pool["all_markets"]), 3)

    def test_best_payout_discloses_when_selected_quote_is_older(self):
        older_best = dict(
            self.rows[0], book="Book A", odds=-400,
            captured_at="2026-12-06T16:00:00Z",
        )
        newer_worse = dict(
            self.rows[0], book="Book B", odds=-450,
            captured_at="2026-12-06T16:05:00Z",
        )
        pool = build_candidate_pool([older_best, newer_worse])
        favorite = pool["likely_winners"][0]
        # Best payout is still retained, but it is explicitly not presented as
        # the freshest available quote.
        self.assertEqual(favorite["book"], "Book A")
        self.assertEqual(favorite["quote_freshness"], "OLDER_THAN_LATEST_AVAILABLE")
        self.assertEqual(
            favorite["latest_available_quote_timestamp"],
            "2026-12-06T16:05:00+00:00",
        )
        self.assertIn("not_current_market_validation", favorite["quote_freshness_scope"])

    def test_quote_without_valid_timestamp_is_not_claimed_fresh(self):
        row = dict(self.rows[0], captured_at="not-a-timestamp")
        pool = build_candidate_pool([row])
        favorite = pool["likely_winners"][0]
        self.assertEqual(favorite["quote_freshness"], "TIMESTAMP_MISSING_OR_INVALID")

    def test_best_quote_comparison_handles_mixed_american_and_decimal_odds(self):
        american = dict(self.rows[0], book="Book A", odds=-450,
                        odds_format="american")
        decimal = dict(self.rows[0], book="Book B", odds=1.24,
                       odds_format="decimal")
        pool = build_candidate_pool([american, decimal])
        favorite = pool["likely_winners"][0]
        self.assertEqual(favorite["book"], "Book B")
        self.assertEqual(favorite["odds_format"], "decimal")
        self.assertEqual(len(pool["all_markets"]), 2)


if __name__ == "__main__":
    unittest.main()

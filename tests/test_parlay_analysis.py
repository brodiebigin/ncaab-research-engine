import unittest

from app.parlay_analysis import evaluate_parlay


class ParlayAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.legs = [
            {"game_id": "g1", "market": "moneyline", "side": "home",
             "odds": -200, "odds_format": "american", "model_probability": 0.70},
            {"game_id": "g2", "market": "moneyline", "side": "home",
             "odds": 1.50, "odds_format": "decimal", "model_probability": 0.65},
        ]

    def test_distinct_games_show_independence_only_as_labeled_estimate(self):
        result = evaluate_parlay(self.legs)
        self.assertAlmostEqual(result["combined_decimal_odds"], 2.25)
        self.assertAlmostEqual(result["break_even_joint_probability"], 1 / 2.25, places=6)
        self.assertAlmostEqual(result["independence_probability_estimate"], 0.455)
        self.assertEqual(result["probability_basis"], "INDEPENDENCE_ASSUMPTION_ONLY")
        self.assertEqual(result["ev_status"], "ASSUMPTION_ONLY_NOT_CALIBRATED")

    def test_same_game_does_not_multiply_leg_probabilities(self):
        legs = [dict(self.legs[0], game_id="same"), dict(self.legs[1], game_id="same")]
        result = evaluate_parlay(legs)
        self.assertTrue(result["same_game_or_unknown_game_correlation"])
        self.assertIsNone(result["independence_probability_estimate"])
        self.assertIsNone(result["estimated_ev_per_unit"])
        self.assertEqual(result["probability_basis"], "UNAVAILABLE_DEPENDENCE_NOT_MODELED")

    def test_supplied_joint_probability_overrides_independence_estimate(self):
        result = evaluate_parlay(self.legs, joint_probability=0.40)
        self.assertAlmostEqual(result["probability_used_for_ev"], 0.40)
        self.assertEqual(result["probability_basis"], "SUPPLIED_JOINT_PROBABILITY")
        self.assertAlmostEqual(result["estimated_ev_per_unit"], -0.10)

    def test_missing_leg_probability_keeps_payout_but_not_ev(self):
        legs = [self.legs[0], dict(self.legs[1], model_probability=None)]
        result = evaluate_parlay(legs)
        self.assertAlmostEqual(result["combined_decimal_odds"], 2.25)
        self.assertIsNone(result["independence_probability_estimate"])
        self.assertIsNone(result["estimated_ev_per_unit"])

    def test_two_leg_candidate_builder_uses_v1_one_outcome_per_distinct_game(self):
        from app.parlay_analysis import build_two_leg_parlay_candidates
        pool = {"likely_winners": [
            {"game_id":"g1","model_version":"original_baseline_v1","matchup":"A at B",
             "side":"home","market":"moneyline","odds":-300,"odds_format":"american",
             "model_probability":0.75,"book":"Book A"},
            {"game_id":"g1","model_version":"original_baseline_v1","matchup":"A at B",
             "side":"away","market":"moneyline","odds":250,"odds_format":"american",
             "model_probability":0.25,"book":"Book A"},
            {"game_id":"g2","model_version":"original_baseline_v1","matchup":"C at D",
             "side":"home","market":"moneyline","odds":-200,"odds_format":"american",
             "model_probability":0.67,"book":"Book B"},
            {"game_id":"g2","model_version":"experimental_v3_hca_neutral_total","matchup":"C at D",
             "side":"home","market":"moneyline","odds":-200,"odds_format":"american",
             "model_probability":0.99,"book":"Book B"},
            {"game_id":"g3","model_version":"original_baseline_v1","matchup":"E at F",
             "side":"home","market":"moneyline","odds":-150,"odds_format":"american",
             "model_probability":0.60,"book":"Book C"},
        ]}
        rows = build_two_leg_parlay_candidates(pool, limit=10)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["leg_1_model_probability"], 0.75)
        self.assertEqual(rows[0]["leg_2_model_probability"], 0.67)
        self.assertEqual(rows[0]["probability_basis"], "INDEPENDENCE_ASSUMPTION_ONLY")
        self.assertEqual(rows[0]["ev_status"], "ASSUMPTION_ONLY_NOT_CALIBRATED")
        self.assertTrue(all(row["not_a_bet_instruction"] for row in rows))

    def test_invalid_ticket_inputs_fail_closed(self):
        with self.assertRaises(ValueError):
            evaluate_parlay(self.legs[:1])
        with self.assertRaises(ValueError):
            evaluate_parlay([self.legs[0], dict(self.legs[1], odds=1.0)])
        with self.assertRaises(ValueError):
            evaluate_parlay(self.legs, joint_probability=1.2)


if __name__ == "__main__":
    unittest.main()

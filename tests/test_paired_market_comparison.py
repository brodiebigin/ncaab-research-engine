import unittest

import pandas as pd

from app.backtest import build_paired_market_probability_comparison


class PairedMarketComparisonTests(unittest.TestCase):
    def test_pairs_moneyline_without_a_numeric_line(self):
        frame = pd.DataFrame([
            {"model_version":"original_baseline_v1","game_id":"ml1","date":"2026-12-03","market":"moneyline","line":None,"model_probability":0.61,"outcome":1},
            {"model_version":"experimental_interaction_v2","game_id":"ml1","date":"2026-12-03","market":"moneyline","line":None,"model_probability":0.59,"outcome":1},
            {"model_version":"original_baseline_v1","game_id":"ml2","date":"2026-12-03","market":"moneyline","line":None,"model_probability":0.42,"outcome":0},
            {"model_version":"experimental_interaction_v2","game_id":"ml2","date":"2026-12-03","market":"moneyline","line":None,"model_probability":0.40,"outcome":0},
        ])
        result = build_paired_market_probability_comparison(frame, period="full_game")
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["market"], "moneyline")
        self.assertEqual(result.iloc[0]["paired_games"], 2)
        self.assertEqual(result.iloc[0]["line_mismatch"], 0)
        self.assertEqual(result.iloc[0]["outcome_mismatch"], 0)

    def test_only_identical_game_market_line_and_outcome_are_paired(self):
        rows = [
            # Exact pairs: two eligible games.
            {"model_version":"original_baseline_v1","game_id":"1","date":"2026-12-03","market":"spread","line":-1.5,"model_probability":0.60,"outcome":1},
            {"model_version":"experimental_interaction_v2","game_id":"1","date":"2026-12-03","market":"spread","line":-1.5,"model_probability":0.55,"outcome":1},
            {"model_version":"original_baseline_v1","game_id":"2","date":"2026-12-03","market":"spread","line":-2.5,"model_probability":0.40,"outcome":0},
            {"model_version":"experimental_interaction_v2","game_id":"2","date":"2026-12-03","market":"spread","line":-2.5,"model_probability":0.45,"outcome":0},
            # Excluded: different lines.
            {"model_version":"original_baseline_v1","game_id":"3","date":"2026-12-03","market":"spread","line":-3.5,"model_probability":0.50,"outcome":1},
            {"model_version":"experimental_interaction_v2","game_id":"3","date":"2026-12-03","market":"spread","line":-4.5,"model_probability":0.60,"outcome":1},
            # Excluded: inconsistent settled outcome for same exact line.
            {"model_version":"original_baseline_v1","game_id":"4","date":"2026-12-03","market":"spread","line":-5.5,"model_probability":0.50,"outcome":1},
            {"model_version":"experimental_interaction_v2","game_id":"4","date":"2026-12-03","market":"spread","line":-5.5,"model_probability":0.60,"outcome":0},
            # Excluded: V1-only observation.
            {"model_version":"original_baseline_v1","game_id":"5","date":"2026-12-03","market":"spread","line":-6.5,"model_probability":0.50,"outcome":1},
        ]
        result = build_paired_market_probability_comparison(
            pd.DataFrame(rows), period="h1", minimum_review_sample=100
        )
        self.assertEqual(len(result), 1)
        row = result.iloc[0]
        self.assertEqual(row["period"], "h1")
        self.assertEqual(row["paired_games"], 2)
        self.assertEqual(row["line_mismatch"], 1)
        self.assertEqual(row["outcome_mismatch"], 1)
        self.assertEqual(row["v1_only"], 1)
        self.assertAlmostEqual(row["v1_brier"], 0.16, places=6)
        self.assertAlmostEqual(row["v2_brier"], 0.2025, places=6)
        self.assertAlmostEqual(row["v2_minus_v1_brier"], 0.0425, places=6)
        self.assertEqual(row["status"], "INSUFFICIENT_SAMPLE")
        self.assertFalse(row["parameter_fitting"])


    def test_pairs_new_v2_model_version_names_without_collapsing_them(self):
        frame = pd.DataFrame([
            {"model_version": "original_baseline_v1", "game_id": "v2x", "date": "2026-12-03",
             "market": "spread", "line": -2.5, "model_probability": 0.62, "outcome": 1},
            {"model_version": "v2_four_factor_matchup_prior_v1_espn", "game_id": "v2x",
             "date": "2026-12-03", "market": "spread", "line": -2.5,
             "model_probability": 0.58, "outcome": 1},
            {"model_version": "v2_interaction_baseline_v1", "game_id": "v2x",
             "date": "2026-12-03", "market": "spread", "line": -2.5,
             "model_probability": 0.60, "outcome": 1},
        ])
        result = build_paired_market_probability_comparison(frame)
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result["v2_model_version"]), {
            "v2_four_factor_matchup_prior_v1_espn", "v2_interaction_baseline_v1"
        })
        self.assertTrue((result["paired_games"] == 1).all())
        self.assertTrue((result["status"] == "INSUFFICIENT_SAMPLE").all())

if __name__ == "__main__":
    unittest.main()

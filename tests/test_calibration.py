import unittest
import pandas as pd

from app.calibration import (
    build_calibration_diagnostics, build_walk_forward_calibration_evaluation,
    combine_market_probability_periods,
)


class CalibrationDiagnosticsTests(unittest.TestCase):
    def test_fixed_width_bins_and_summary_exclude_pushes_and_invalid_rows(self):
        detail = pd.DataFrame([
            {"model_version": "v1", "market": "spread", "model_probability": 0.10, "outcome": 0},
            {"model_version": "v1", "market": "spread", "model_probability": 0.20, "outcome": 1},
            {"model_version": "v1", "market": "spread", "model_probability": 1.00, "outcome": 1},
            {"model_version": "v1", "market": "spread", "model_probability": 0.50, "outcome": None},
            {"model_version": "v1", "market": "spread", "model_probability": 1.20, "outcome": 1},
        ])
        bins, summary = build_calibration_diagnostics(
            detail, period="full_game", bin_count=5, minimum_bin_sample=2
        )
        self.assertEqual(int(summary.iloc[0]["observations"]), 3)
        self.assertEqual(int(summary.iloc[0]["populated_bins"]), 3)
        self.assertEqual(int(summary.iloc[0]["underpowered_bins"]), 3)
        self.assertEqual(int(bins.iloc[-1]["bin_index"]), 4)
        self.assertEqual(bins.iloc[-1]["bin_upper"], 1.0)
        self.assertEqual(summary.iloc[0]["status"], "INSUFFICIENT_SAMPLE")
        self.assertFalse(bool(summary.iloc[0]["parameter_fitting"]))
        self.assertEqual(int(summary.iloc[0]["wins"]), 2)
        self.assertEqual(int(summary.iloc[0]["losses"]), 1)
        self.assertGreaterEqual(float(summary.iloc[0]["brier_score"]), 0.0)
        self.assertGreaterEqual(float(summary.iloc[0]["log_loss"]), 0.0)
        self.assertEqual(int(summary.iloc[0]["minimum_group_sample"]), 100)
        self.assertIsNone(summary.iloc[0]["calibration_slope"])
        self.assertEqual(summary.iloc[0]["slope_intercept_status"], "INSUFFICIENT_SAMPLE")

    def test_empty_or_missing_schema_returns_empty_outputs(self):
        bins, summary = build_calibration_diagnostics(pd.DataFrame())
        self.assertTrue(bins.empty)
        self.assertTrue(summary.empty)

    def test_calibration_in_large_and_ece_are_weighted(self):
        detail = pd.DataFrame([
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.80, "outcome": 1},
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.80, "outcome": 1},
            {"model_version": "v1", "market": "moneyline", "model_probability": 0.40, "outcome": 0},
        ])
        _, summary = build_calibration_diagnostics(detail, bin_count=2, minimum_bin_sample=1)
        row = summary.iloc[0]
        self.assertAlmostEqual(row["calibration_in_large"], 0.0)
        self.assertAlmostEqual(row["expected_calibration_error"], 0.266667, places=5)
        self.assertEqual(row["status"], "INSUFFICIENT_SAMPLE")
        self.assertAlmostEqual(row["brier_score"], 0.08, places=6)
        self.assertGreater(row["log_loss"], 0.0)
        self.assertFalse(bool(row["parameter_fitting"]))

    def test_slope_intercept_are_diagnostic_only_and_sample_gated(self):
        rows = []
        for probability, wins in [(0.2, 5), (0.4, 10), (0.6, 15), (0.8, 20)]:
            for index in range(25):
                rows.append({"model_version": "v1", "market": "spread", "model_probability": probability, "outcome": 1 if index < wins else 0})
        _, summary = build_calibration_diagnostics(pd.DataFrame(rows))
        row = summary.iloc[0]
        self.assertEqual(int(row["observations"]), 100)
        self.assertEqual(row["slope_intercept_status"], "DIAGNOSTIC_ONLY")
        self.assertAlmostEqual(float(row["calibration_intercept"]), 0.0, delta=0.05)
        self.assertAlmostEqual(float(row["calibration_slope"]), 1.0, delta=0.1)
        self.assertFalse(bool(row["parameter_fitting"]))

    def test_invalid_thresholds_raise(self):
        with self.assertRaises(ValueError):
            build_calibration_diagnostics(pd.DataFrame(), bin_count=0)


    def test_combined_calibration_data_explicitly_labels_each_period(self):
        full_game = pd.DataFrame([
            {"model_version": "v1", "market": "spread", "date": "2026-01-01",
             "model_probability": 0.55, "outcome": 1, "game_id": "fg-1"}
        ])
        first_half = pd.DataFrame([
            {"model_version": "v1", "market": "spread", "period": "full_game",
             "date": "2026-01-01", "model_probability": 0.60,
             "outcome": 0, "game_id": "h1-1"}
        ])
        combined = combine_market_probability_periods(full_game, first_half)
        self.assertEqual(combined["period"].tolist(), ["full_game", "h1"])
        _, summary = build_walk_forward_calibration_evaluation(
            combined, minimum_training_observations=100
        )
        self.assertEqual(set(summary["period"]), {"full_game", "h1"})
        self.assertTrue(summary["status"].eq("INSUFFICIENT_PRIOR_HISTORY").all())


    def test_period_aware_walk_forward_includes_h1_and_full_game_independently(self):
        from app.calibration import build_period_aware_walk_forward_calibration_evaluation
        full_rows = []
        h1_rows = []
        for index in range(3):
            full_rows.append({"model_version": "v1", "market": "spread", "model_probability": 0.55, "outcome": index % 2, "date": f"2026-01-0{index + 1}", "game_id": f"fg-{index}"})
            h1_rows.append({"model_version": "v1", "market": "total", "model_probability": 0.60, "outcome": (index + 1) % 2, "date": f"2026-01-0{index + 1}", "game_id": f"h1-{index}"})
        detail, summary = build_period_aware_walk_forward_calibration_evaluation(
            pd.DataFrame(full_rows), pd.DataFrame(h1_rows),
            minimum_training_observations=100,
        )
        self.assertEqual(set(summary["period"]), {"full_game", "h1"})
        self.assertEqual(set(summary["market"]), {"spread", "total"})
        self.assertTrue(summary["status"].eq("INSUFFICIENT_PRIOR_HISTORY").all())
        self.assertTrue(detail.empty)

    def test_walk_forward_calibration_uses_only_strictly_prior_dates(self):
        rows = []
        for index in range(100):
            probability = 0.3 if index < 50 else 0.7
            win = index < 15 if index < 50 else index < 85
            rows.append({"model_version": "v1", "market": "spread", "model_probability": probability, "outcome": int(win), "date": (pd.Timestamp("2026-01-01") + pd.Timedelta(days=index)).strftime("%Y-%m-%d"), "game_id": f"g{index}"})
        rows.extend([
            {"model_version": "v1", "market": "spread", "model_probability": 0.4, "outcome": 0, "date": "2026-04-11", "game_id": "target-1"},
            {"model_version": "v1", "market": "spread", "model_probability": 0.6, "outcome": 1, "date": "2026-04-12", "game_id": "target-2"},
        ])
        detail, summary = build_walk_forward_calibration_evaluation(pd.DataFrame(rows), minimum_training_observations=100)
        self.assertEqual(len(detail), 2)
        self.assertEqual(int(detail.iloc[0]["training_observations"]), 100)
        self.assertEqual(detail.iloc[0]["training_through_date"], "2026-04-10")
        self.assertEqual(detail.iloc[0]["target_date"], "2026-04-11")
        self.assertEqual(summary.iloc[0]["status"], "WALK_FORWARD_EVALUATION_ONLY")
        self.assertTrue(bool(summary.iloc[0]["training_fit_performed"]))
        self.assertFalse(bool(summary.iloc[0]["production_map_applied"]))

    def test_walk_forward_calibration_stays_blocked_below_prior_sample_gate(self):
        rows = [{"model_version": "v1", "market": "total", "model_probability": 0.55, "outcome": i % 2, "date": (pd.Timestamp("2026-01-01") + pd.Timedelta(days=i)).strftime("%Y-%m-%d"), "game_id": str(i)} for i in range(20)]
        detail, summary = build_walk_forward_calibration_evaluation(pd.DataFrame(rows), minimum_training_observations=100)
        self.assertTrue(detail.empty)
        self.assertEqual(summary.iloc[0]["status"], "INSUFFICIENT_PRIOR_HISTORY")
        self.assertEqual(int(summary.iloc[0]["calibrated_observations"]), 0)
        self.assertFalse(bool(summary.iloc[0]["training_fit_performed"]))
        self.assertFalse(bool(summary.iloc[0]["production_map_applied"]))


    def test_walk_forward_keeps_full_game_and_first_half_separate(self):
        rows = []
        for index in range(99):
            rows.append({"model_version": "v1", "market": "spread", "period": "full_game", "model_probability": 0.5, "outcome": index % 2, "date": (pd.Timestamp("2026-01-01") + pd.Timedelta(days=index)).strftime("%Y-%m-%d"), "game_id": f"fg-{index}"})
        rows.append({"model_version": "v1", "market": "spread", "period": "h1", "model_probability": 0.5, "outcome": 1, "date": "2026-04-10", "game_id": "h1-prior"})
        rows.extend([
            {"model_version": "v1", "market": "spread", "period": "full_game", "model_probability": 0.5, "outcome": 1, "date": "2026-04-11", "game_id": "fg-target"},
            {"model_version": "v1", "market": "spread", "period": "h1", "model_probability": 0.5, "outcome": 0, "date": "2026-04-11", "game_id": "h1-target"},
        ])
        detail, summary = build_walk_forward_calibration_evaluation(pd.DataFrame(rows), minimum_training_observations=100)
        self.assertTrue(detail.empty)
        self.assertEqual(set(summary["period"]), {"full_game", "h1"})
        self.assertTrue(summary["status"].eq("INSUFFICIENT_PRIOR_HISTORY").all())



    def test_moneyline_calibration_comparison_uses_identical_games_and_no_vig_market(self):
        from app.calibration import build_moneyline_market_calibration_comparison
        model = pd.DataFrame([
            {"model_version": "v1", "game_id": "g1", "market": "moneyline", "model_probability": 0.70, "outcome": 1},
            {"model_version": "v1", "game_id": "g2", "market": "moneyline", "model_probability": 0.40, "outcome": 0},
            {"model_version": "v1", "game_id": "g3", "market": "spread", "model_probability": 0.80, "outcome": 1},
            {"model_version": "v2", "game_id": "g1", "market": "moneyline", "model_probability": 0.60, "outcome": 1},
        ])
        market = pd.DataFrame([
            {"game_id": "g1", "median_home_no_vig_probability": 0.65, "actual_home_win": 1},
            {"game_id": "g2", "median_home_no_vig_probability": 0.45, "actual_home_win": 0},
            {"game_id": "g4", "median_home_no_vig_probability": 0.90, "actual_home_win": 1},
        ])
        result = build_moneyline_market_calibration_comparison(
            model, market, minimum_sample=1, bootstrap_iterations=200, seed=7
        )
        v1 = result[result["model_version"] == "v1"].iloc[0]
        v2 = result[result["model_version"] == "v2"].iloc[0]
        self.assertEqual(int(v1["paired_games"]), 2)
        self.assertEqual(int(v2["paired_games"]), 1)
        self.assertEqual(v1["status"], "PAIRED_EVALUATION_ONLY")
        self.assertAlmostEqual(float(v1["model_brier"]), (0.30**2 + 0.40**2) / 2, places=6)
        self.assertAlmostEqual(float(v1["market_brier"]), (0.35**2 + 0.45**2) / 2, places=6)
        self.assertEqual(v1["date_block_ci_status"], "MISSING_GAME_DATES")
        self.assertIsNone(v1["brier_delta_date_block_ci95_low"])

    def test_moneyline_market_comparison_reports_date_block_intervals(self):
        from app.calibration import build_moneyline_market_calibration_comparison
        model = []
        market = []
        for date_index, day in enumerate(["2026-12-01", "2026-12-02", "2026-12-03"]):
            for game_index in range(4):
                game_id = f"{date_index}-{game_index}"
                home_won = int((date_index + game_index) % 2 == 0)
                model.append({
                    "model_version": "v1", "game_id": game_id, "date": day,
                    "market": "moneyline",
                    "model_probability": 0.65 if home_won else 0.35,
                    "outcome": home_won,
                })
                market.append({
                    "game_id": game_id,
                    "median_home_no_vig_probability": 0.55 if home_won else 0.45,
                    "actual_home_win": home_won,
                })
        result = build_moneyline_market_calibration_comparison(
            pd.DataFrame(model), pd.DataFrame(market),
            minimum_sample=1, bootstrap_iterations=200, seed=23,
        )
        row = result.iloc[0]
        self.assertEqual(int(row["paired_games"]), 12)
        self.assertEqual(int(row["evaluation_dates"]), 3)
        self.assertEqual(row["date_block_ci_status"], "AVAILABLE")
        self.assertIsNotNone(row["brier_delta_date_block_ci95_low"])
        self.assertIsNotNone(row["brier_delta_date_block_ci95_high"])
        self.assertIsNotNone(row["log_loss_delta_date_block_ci95_low"])
        self.assertIsNotNone(row["log_loss_delta_date_block_ci95_high"])
        self.assertEqual(
            row["uncertainty_method"],
            "PAIRED_GAME_AND_PAIRED_EVALUATION_DATE_BLOCK_BOOTSTRAP",
        )

    def test_moneyline_calibration_comparison_rejects_outcome_mismatch(self):
        from app.calibration import build_moneyline_market_calibration_comparison
        model = pd.DataFrame([
            {"model_version": "v1", "game_id": "g1", "market": "moneyline", "model_probability": 0.7, "outcome": 1},
        ])
        market = pd.DataFrame([
            {"game_id": "g1", "median_home_no_vig_probability": 0.6, "actual_home_win": 0},
        ])
        self.assertTrue(build_moneyline_market_calibration_comparison(model, market).empty)



    def test_moneyline_walk_forward_uses_strictly_prior_settled_dates(self):
        from app.calibration import build_period_aware_walk_forward_calibration_evaluation
        rows = []
        outcomes = [0, 1, 1, 0, 0, 1, 0, 1, 1, 0]
        for index in range(20):
            rows.append({
                "model_version": "v2",
                "market": "moneyline",
                "model_probability": 0.35 if index % 2 == 0 else 0.65,
                "outcome": outcomes[index % len(outcomes)],
                "date": (pd.Timestamp("2026-11-01") + pd.Timedelta(days=index)).strftime("%Y-%m-%d"),
                "game_id": f"prior-{index}",
            })
        rows.extend([
            {"model_version": "v2", "market": "moneyline", "model_probability": 0.62,
             "outcome": 1, "date": "2026-11-21", "game_id": "target-a"},
            {"model_version": "v2", "market": "moneyline", "model_probability": 0.38,
             "outcome": 0, "date": "2026-11-21", "game_id": "target-b"},
        ])
        detail, summary = build_period_aware_walk_forward_calibration_evaluation(
            pd.DataFrame(rows), None, minimum_training_observations=20
        )
        self.assertEqual(len(detail), 2)
        self.assertEqual(set(detail["market"]), {"moneyline"})
        self.assertTrue((detail["training_through_date"] < detail["target_date"]).all())
        self.assertTrue((detail["training_observations"] == 20).all())
        self.assertTrue(summary["status"].eq("WALK_FORWARD_EVALUATION_ONLY").all())
        self.assertTrue(summary["training_fit_performed"].all())
        self.assertFalse(summary["production_map_applied"].any())



    def test_walk_forward_reports_date_block_confidence_intervals(self):
        rows = []
        for index in range(100):
            rows.append({
                "model_version": "v1", "market": "moneyline",
                "model_probability": 0.4 + (index % 2) * 0.2,
                "outcome": 1 if index % 4 in (0, 3) else 0,
                "date": (pd.Timestamp("2026-01-01") + pd.Timedelta(days=index)).strftime("%Y-%m-%d"),
                "game_id": f"train-{index}",
            })
        for date_index, day in enumerate(["2026-04-11", "2026-04-12", "2026-04-13"]):
            for game_index in range(2):
                rows.append({
                    "model_version": "v1", "market": "moneyline",
                    "model_probability": 0.55, "outcome": (date_index + game_index) % 2,
                    "date": day, "game_id": f"target-{date_index}-{game_index}",
                })
        _, summary = build_walk_forward_calibration_evaluation(
            pd.DataFrame(rows), minimum_training_observations=100,
            bootstrap_iterations=100, seed=19,
        )
        result = summary.iloc[0]
        self.assertEqual(int(result["evaluation_dates"]), 3)
        self.assertEqual(result["evaluation_start_date"], "2026-04-11")
        self.assertEqual(result["evaluation_end_date"], "2026-04-13")
        self.assertEqual(result["uncertainty_method"], "PAIRED_TARGET_DATE_BLOCK_BOOTSTRAP")
        self.assertIsNotNone(result["brier_improvement_ci95_low"])
        self.assertIsNotNone(result["brier_improvement_ci95_high"])

    def test_walk_forward_moneyline_market_comparison_uses_identical_oos_games(self):
        from app.calibration import build_walk_forward_moneyline_market_comparison
        walk = pd.DataFrame([
            {"model_version": "v2", "period": "full_game", "market": "moneyline",
             "game_id": "g1", "target_date": "2026-12-06",
             "raw_probability": 0.60, "calibrated_probability": 0.65, "outcome": 1},
            {"model_version": "v2", "period": "full_game", "market": "moneyline",
             "game_id": "g2", "target_date": "2026-12-07",
             "raw_probability": 0.40, "calibrated_probability": 0.45, "outcome": 0},
            {"model_version": "v2", "period": "full_game", "market": "moneyline",
             "game_id": "g3", "target_date": "2026-12-08",
             "raw_probability": 0.80, "calibrated_probability": 0.75, "outcome": 1},
            {"model_version": "v2", "period": "h1", "market": "moneyline",
             "game_id": "h1", "target_date": "2026-12-06",
             "raw_probability": 0.70, "calibrated_probability": 0.72, "outcome": 1},
            {"model_version": "v2", "period": "full_game", "market": "spread",
             "game_id": "spread-only", "target_date": "2026-12-06",
             "raw_probability": 0.90, "calibrated_probability": 0.91, "outcome": 1},
        ])
        market = pd.DataFrame([
            {"game_id": "g1", "median_home_no_vig_probability": 0.62, "actual_home_win": 1},
            {"game_id": "g2", "median_home_no_vig_probability": 0.42, "actual_home_win": 0},
            {"game_id": "g3", "median_home_no_vig_probability": 0.55, "actual_home_win": 0},
            {"game_id": "g4", "median_home_no_vig_probability": 0.90, "actual_home_win": 1},
        ])
        result = build_walk_forward_moneyline_market_comparison(
            walk, market, minimum_sample=2, bootstrap_iterations=100, seed=9
        )
        self.assertEqual(len(result), 1)
        row = result.iloc[0]
        self.assertEqual(int(row["walk_forward_games"]), 3)
        self.assertEqual(int(row["market_games"]), 4)
        self.assertEqual(int(row["paired_oos_games"]), 2)
        self.assertEqual(int(row["oos_games_without_market"]), 0)
        self.assertEqual(int(row["market_games_without_oos_model"]), 1)
        self.assertEqual(int(row["oos_market_outcome_mismatch_games"]), 1)
        self.assertEqual(int(row["evaluation_dates"]), 2)
        self.assertEqual(row["status"], "OOS_PAIRED_EVALUATION_ONLY")
        self.assertAlmostEqual(float(row["raw_brier"]), (0.40**2 + 0.40**2) / 2, places=6)
        self.assertAlmostEqual(float(row["calibrated_brier"]), (0.35**2 + 0.45**2) / 2, places=6)
        self.assertEqual(row["uncertainty_method"], "PAIRED_TARGET_DATE_BLOCK_BOOTSTRAP")
        self.assertAlmostEqual(float(row["market_blend_model_weight"]), 0.20)
        # The market blend is evaluated on the exact same two OOS games.
        self.assertAlmostEqual(
            float(row["raw_market_blend_brier"]),
            (((0.20 * 0.60 + 0.80 * 0.62) - 1) ** 2
             + ((0.20 * 0.40 + 0.80 * 0.42) - 0) ** 2) / 2,
            places=6,
        )
        self.assertIsNotNone(row["raw_blend_minus_market_brier_ci95_low"])
        self.assertIsNotNone(row["calibrated_blend_minus_market_log_loss_ci95_high"])

    def test_walk_forward_moneyline_market_comparison_rejects_outcome_mismatch(self):
        from app.calibration import build_walk_forward_moneyline_market_comparison
        walk = pd.DataFrame([{
            "model_version": "v1", "period": "full_game", "market": "moneyline",
            "game_id": "g1", "target_date": "2026-12-06",
            "raw_probability": 0.7, "calibrated_probability": 0.7, "outcome": 1,
        }])
        market = pd.DataFrame([{
            "game_id": "g1", "median_home_no_vig_probability": 0.6, "actual_home_win": 0,
        }])
        result = build_walk_forward_moneyline_market_comparison(walk, market)
        self.assertEqual(int(result.iloc[0]["paired_oos_games"]), 0)
        self.assertEqual(result.iloc[0]["status"], "NO_PAIRED_OOS_MARKET_GAMES")


if __name__ == "__main__":
    unittest.main()

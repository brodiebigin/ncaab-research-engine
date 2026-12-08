import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.historical_factor_ablation import (
    _date_block_bootstrap_mean_ci,
    _v5_output_cohort_diagnostics,
    _v6_output_cohort_diagnostics,
    _v6_output_cohort_diagnostics,
    evaluate_historical_four_factor_ablation,
)


def team_row(game_id, date_time, team_id, opponent_id, team_name, score, opp_score,
             winner, fgm, fga, tpm, fta, oreb, dreb, turnovers):
    return {
        "game_id": game_id,
        "season": 2027,
        "game_date_time": date_time,
        "team_id": team_id,
        "opponent_team_id": opponent_id,
        "team_name": team_name,
        "team_score": score,
        "opponent_team_score": opp_score,
        "team_winner": winner,
        "field_goals_made": fgm,
        "field_goals_attempted": fga,
        "three_point_field_goals_made": tpm,
        "free_throws_attempted": fta,
        "offensive_rebounds": oreb,
        "defensive_rebounds": dreb,
        "total_turnovers": turnovers,
    }


class HistoricalFactorAblationTests(unittest.TestCase):
    def test_v5_uncertainty_resamples_target_dates_as_clusters(self):
        values = pd.Series([-1.0, -1.0, 3.0, 3.0])
        dates = pd.Series(["2026-12-01", "2026-12-01", "2026-12-02", "2026-12-02"])
        result = _date_block_bootstrap_mean_ci(values, dates, iterations=1000, seed=17)
        self.assertEqual(result["games"], 4)
        self.assertEqual(result["dates"], 2)
        self.assertEqual(result["mean"], 1.0)
        self.assertLess(result["ci_low"], 1.0)
        self.assertGreater(result["ci_high"], 1.0)

    def test_v5_uncertainty_with_one_date_fails_closed(self):
        result = _date_block_bootstrap_mean_ci(
            pd.Series([-1.0, 2.0]), pd.Series(["2026-12-01", "2026-12-01"])
        )
        self.assertEqual(result["games"], 2)
        self.assertEqual(result["dates"], 1)
        self.assertIsNone(result["ci_low"])
        self.assertIsNone(result["ci_high"])

    def test_v5_margin_and_total_metrics_use_independent_cohorts(self):
        rows = pd.DataFrame({
            "date": ["2026-12-01", "2026-12-01", "2026-12-02"],
            "v5_margin_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v5_total_status": ["APPLIED", "APPLIED", "INVALID_CURRENT_FEATURES"],
            "v5_status": ["APPLIED", "APPLIED", "PARTIAL"],
            "v5_margin_abs_error": [2.0, 4.0, 6.0],
            "base_v2_margin_abs_error": [3.0, 5.0, 7.0],
            "v2_four_factor_margin_abs_error": [2.5, 4.5, 6.5],
            "v5_total_abs_error": [10.0, 12.0, 0.0],
            "base_v2_total_abs_error": [9.0, 14.0, 0.0],
            "v2_four_factor_total_abs_error": [11.0, 13.0, 0.0],
        })
        result = _v5_output_cohort_diagnostics(rows)
        self.assertEqual(result["v5_learned_four_factor_applied_games"], 2)
        self.assertEqual(result["v5_margin_evaluation_games"], 3)
        self.assertEqual(result["v5_total_evaluation_games"], 2)
        self.assertEqual(result["v5_partial_applied_games"], 1)
        self.assertEqual(result["v5_learned_margin_mae"], 4.0)
        self.assertEqual(result["v5_learned_total_mae"], 11.0)
        self.assertEqual(result["v5_margin_mae_delta_vs_v2_base"], -1.0)
        self.assertEqual(result["v5_total_mae_delta_vs_v2_base"], -0.5)


    def test_v6_diagnostics_compare_adaptive_to_fixed_and_base_on_separate_cohorts(self):
        rows = pd.DataFrame({
            "date": ["2026-12-01", "2026-12-01", "2026-12-02"],
            "v6_margin_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v6_total_status": ["APPLIED", "INVALID_CURRENT_FEATURES", "APPLIED"],
            "v6_status": ["APPLIED", "PARTIAL", "APPLIED"],
            "v5_margin_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v5_total_status": ["APPLIED", "INVALID_CURRENT_FEATURES", "APPLIED"],
            "v6_margin_abs_error": [1.0, 3.0, 5.0],
            "v5_margin_abs_error": [2.0, 4.0, 6.0],
            "base_v2_margin_abs_error": [3.0, 5.0, 7.0],
            "v6_total_abs_error": [8.0, 0.0, 12.0],
            "v5_total_abs_error": [10.0, 0.0, 14.0],
            "base_v2_total_abs_error": [9.0, 0.0, 15.0],
            "v6_margin_alpha": [25.0, 25.0, 100.0],
            "v6_total_alpha": [5.0, None, 25.0],
        })
        result = _v6_output_cohort_diagnostics(rows)
        self.assertEqual(result["v6_margin_evaluation_games"], 3)
        self.assertEqual(result["v6_total_evaluation_games"], 2)
        self.assertEqual(result["v6_partial_applied_games"], 1)
        self.assertEqual(result["v6_margin_mae"], 3.0)
        self.assertEqual(result["v6_total_mae"], 10.0)
        self.assertEqual(result["v6_margin_mae_delta_vs_v5_fixed_alpha"], -1.0)
        self.assertEqual(result["v6_total_mae_delta_vs_v5_fixed_alpha"], -2.0)
        self.assertEqual(result["v6_selected_margin_alpha_median"], 25.0)

    def test_v6_vs_v5_uses_intersection_of_applied_cohorts(self):
        rows = pd.DataFrame({
            "date": ["2026-12-01", "2026-12-02", "2026-12-03"],
            "v6_margin_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v6_total_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v5_margin_status": ["APPLIED", "INSUFFICIENT_PRIOR_GAMES", "APPLIED"],
            "v5_total_status": ["APPLIED", "APPLIED", "INVALID_CURRENT_FEATURES"],
            "v6_status": ["APPLIED", "APPLIED", "APPLIED"],
            "v6_margin_abs_error": [1.0, 1.0, 1.0],
            "v5_margin_abs_error": [2.0, 99.0, 4.0],
            "base_v2_margin_abs_error": [3.0, 3.0, 3.0],
            "v6_total_abs_error": [1.0, 1.0, 1.0],
            "v5_total_abs_error": [2.0, 3.0, 99.0],
            "base_v2_total_abs_error": [3.0, 3.0, 3.0],
            "v6_margin_alpha": [25.0, 25.0, 25.0],
            "v6_total_alpha": [25.0, 25.0, 25.0],
        })
        result = _v6_output_cohort_diagnostics(rows)
        self.assertEqual(result["v6_margin_evaluation_games"], 3)
        self.assertEqual(result["v6_total_evaluation_games"], 3)
        self.assertEqual(result["v6_margin_v5_comparable_games"], 2)
        self.assertEqual(result["v6_total_v5_comparable_games"], 2)
        self.assertEqual(result["v6_margin_mae_delta_vs_v5_fixed_alpha"], -2.0)
        self.assertEqual(result["v6_total_mae_delta_vs_v5_fixed_alpha"], -1.5)

    def test_four_factor_adjustment_uses_only_box_scores_before_tip(self):
        prior = [
            team_row("g1", "2026-12-01T22:00:00Z", "H", "O1", "Home U",
                     88, 75, True, 30, 60, 8, 20, 10, 20, 10),
            team_row("g1", "2026-12-01T22:00:00Z", "O1", "H", "Opponent One",
                     75, 88, False, 24, 60, 5, 18, 8, 18, 15),
            team_row("g2", "2026-12-02T22:00:00Z", "A", "O2", "Away U",
                     80, 72, True, 26, 60, 7, 16, 9, 19, 14),
            team_row("g2", "2026-12-02T22:00:00Z", "O2", "A", "Opponent Two",
                     72, 80, False, 25, 60, 6, 20, 9, 20, 12),
            # This 3 PM ET game may finish after the target 6 PM ET tip; exclude the entire date.
            team_row("g3", "2026-12-03T20:00:00Z", "H", "O2", "Home U",
                     100, 60, True, 35, 60, 10, 20, 12, 20, 8),
            team_row("g3", "2026-12-03T20:00:00Z", "O2", "H", "Opponent Two",
                     60, 100, False, 20, 60, 4, 15, 7, 18, 18),
        ]
        backtest = pd.DataFrame([{
            "game_id": "target",
            "home_team_result": "Home U",
            "away_team_result": "Away U",
            "date_result": "12/03/2026",
            "tip_time_result": "6:00 PM ET",
            "v2_model": "Torvik midpoint plus shrunk offense-defense interaction; neutral-site aware",
            "projected_margin_home": 3.0,
            "projected_total": 149.0,
            "v2_projected_margin_home": 4.0,
            "v2_projected_total": 150.0,
            "v2_projected_pace": 68.0,
            "actual_margin_home": 7.0,
            "actual_total": 147.0,
        }])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_box.csv"
            pd.DataFrame(prior).to_csv(path, index=False)
            rows, summary = evaluate_historical_four_factor_ablation(
                backtest, path, 2027, minimum_games=1
            )
        self.assertEqual(summary["games"], 1)
        self.assertEqual(summary["v1_margin_mae_same_games"], 4.0)
        self.assertEqual(summary["v1_total_mae_same_games"], 2.0)
        self.assertEqual(summary["missing_v2_projection_rows"], 0)
        self.assertEqual(rows.iloc[0]["tip_time_utc"], "2026-12-03T23:00:00+00:00")
        self.assertEqual(rows.iloc[0]["home_factor_games"], 1)
        self.assertEqual(rows.iloc[0]["away_factor_games"], 1)
        self.assertNotEqual(rows.iloc[0]["home_factor_adjustment_per100"], 0.0)
        self.assertTrue(pd.notna(rows.iloc[0]["v2_four_factor_projected_total"]))
        self.assertEqual(summary["snapshot_policy"], "prior_eastern_calendar_day_only")
        self.assertTrue(summary["same_day_games_excluded"])
        self.assertFalse(summary["v2_fixed_parameter_fitting"])
        self.assertTrue(summary["v5_parameter_fitting"])
        self.assertEqual(summary["v5_learned_four_factor_applied_games"], 0)
        # One target date cannot support a date-cluster confidence interval.
        self.assertEqual(summary["four_factor_margin_bootstrap_dates"], 1)
        self.assertIsNone(summary["four_factor_margin_delta_ci95_low"])
        self.assertEqual(summary["v2_four_factor_margin_vs_v1_bootstrap_dates"], 1)
        self.assertIsNone(summary["v2_four_factor_margin_delta_vs_v1_ci95_low"])
        self.assertIn("date cluster bootstrap", summary["base_factor_uncertainty_method"])
        self.assertFalse(summary["betting_roi_claimed"])

    def test_empty_backtest_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_box.csv"
            pd.DataFrame([{"unused": 1}]).to_csv(path, index=False)
            rows, summary = evaluate_historical_four_factor_ablation(
                pd.DataFrame(), path, 2027
            )
        self.assertTrue(rows.empty)
        self.assertEqual(summary["status"], "NO_DATA")


if __name__ == "__main__":
    unittest.main()

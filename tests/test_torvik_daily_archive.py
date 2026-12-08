import tempfile
import unittest
from pathlib import Path

import pandas as pd

from collectors.torvik_daily_archive import validate_daily_archive, update_daily_archive
from app.ratings_history import (
    _apply_walk_forward_hca_residual_adjustment,
    evaluate_torvik_daily_archive_backtest,
)


class TorvikDailyArchiveTests(unittest.TestCase):
    def test_archive_validation_maps_source_columns_and_rejects_wrong_season(self):
        source = pd.DataFrame([
            {"season": 2027, "date": "2026-12-03", "team": "Home U",
             "adj_oe": 112.0, "adj_de": 98.0, "adj_tempo": 70.0},
            {"season": 2026, "date": "2026-12-03", "team": "Old U",
             "adj_oe": 105.0, "adj_de": 101.0, "adj_tempo": 68.0},
        ])
        clean = validate_daily_archive(source, 2027)
        self.assertEqual(len(clean), 1)
        self.assertEqual(clean.iloc[0]["team"], "Home U")
        self.assertEqual(float(clean.iloc[0]["adj_oe"]), 112.0)

    def test_archive_update_deduplicates_season_date_team(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive.csv"
            rows = pd.DataFrame([
                {"season": 2027, "date": "2026-12-03", "team": "Home U",
                 "adj_oe": 110.0, "adj_de": 99.0, "adj_tempo": 70.0},
                {"season": 2027, "date": "2026-12-03", "team": "Home U",
                 "adj_oe": 111.0, "adj_de": 98.0, "adj_tempo": 71.0},
            ])
            saved = update_daily_archive(path, rows)
            self.assertEqual(len(saved), 1)
            self.assertEqual(float(saved.iloc[0]["adj_oe"]), 111.0)

    def test_backtest_excludes_unknown_neutral_site_instead_of_assuming_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            archive = root / "archive.csv"
            pd.DataFrame([{
                "game_id": "g1", "date": "12/04/2026", "home_team": "Home U",
                "away_team": "Away U", "status": "final", "home_score": 80,
                "away_score": 70, "neutral_site": "", "season": 2027,
            }]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"season": 2027, "date": "2026-12-03", "team": "Home U",
                 "adj_oe": 115.0, "adj_de": 95.0, "adj_tempo": 70.0},
                {"season": 2027, "date": "2026-12-03", "team": "Away U",
                 "adj_oe": 100.0, "adj_de": 105.0, "adj_tempo": 68.0},
            ]).to_csv(archive, index=False)
            rows, summary = evaluate_torvik_daily_archive_backtest(schedule, archive)
        self.assertTrue(rows.empty)
        self.assertEqual(summary["games"], 0)
        self.assertEqual(summary["unknown_neutral_site_excluded"], 1)
        self.assertEqual(summary["status"], "WAITING_FOR_VENUE_METADATA")


    def test_walk_forward_hca_adjustment_uses_only_strictly_prior_dates(self):
        rows = []
        for index in range(50):
            rows.append({
                "date": "12/01/2026", "neutral_site": False,
                "projected_margin_home": 0.0, "actual_margin_home": 5.0,
            })
        for index in range(20):
            rows.append({
                "date": "12/01/2026", "neutral_site": True,
                "projected_margin_home": 0.0, "actual_margin_home": 0.0,
            })
        # Extreme same-day residuals must not enter the target game's training set.
        for index in range(50):
            rows.append({
                "date": "12/02/2026", "neutral_site": False,
                "projected_margin_home": 0.0, "actual_margin_home": 100.0,
            })
        rows.extend([
            {"date": "12/02/2026", "neutral_site": False,
             "projected_margin_home": 0.0, "actual_margin_home": 5.0,
             "game_id": "target-home"},
            {"date": "12/02/2026", "neutral_site": True,
             "projected_margin_home": 0.0, "actual_margin_home": 0.0,
             "game_id": "target-neutral"},
        ])
        adjusted = _apply_walk_forward_hca_residual_adjustment(pd.DataFrame(rows))
        home = adjusted.loc[adjusted.get("game_id").eq("target-home")].iloc[0]
        neutral = adjusted.loc[adjusted.get("game_id").eq("target-neutral")].iloc[0]
        expected = 5.0 * (50 / 150) * (20 / 60)
        self.assertEqual(home["hca_training_home_games"], 50)
        self.assertEqual(home["hca_training_neutral_games"], 20)
        self.assertAlmostEqual(home["hca_adjustment_points"], expected, places=6)
        self.assertEqual(neutral["hca_adjustment_points"], 0.0)
        self.assertEqual(neutral["hca_adjusted_projected_margin_home"], 0.0)


    def test_backtest_uses_only_prior_calendar_day_snapshot_and_scores_v1_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            archive = root / "archive.csv"
            pd.DataFrame([{
                "game_id": "g1", "date": "2026-12-04T02:00:00Z", "home_team": "Home U",
                "away_team": "Away U", "status": "final", "home_score": 80,
                "away_score": 70, "neutral_site": False, "season": 2027,
            }]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"season": 2027, "date": "2026-12-02", "team": "Home U",
                 "adj_oe": 115.0, "adj_de": 95.0, "adj_tempo": 70.0},
                {"season": 2027, "date": "2026-12-02", "team": "Away U",
                 "adj_oe": 100.0, "adj_de": 105.0, "adj_tempo": 68.0},
                # Same-day ratings must never be selected.
                {"season": 2027, "date": "2026-12-03", "team": "Home U",
                 "adj_oe": 140.0, "adj_de": 80.0, "adj_tempo": 75.0},
                {"season": 2027, "date": "2026-12-03", "team": "Away U",
                 "adj_oe": 80.0, "adj_de": 120.0, "adj_tempo": 75.0},
            ]).to_csv(archive, index=False)
            rows, summary = evaluate_torvik_daily_archive_backtest(schedule, archive)
            self.assertEqual(summary["games"], 1)
            self.assertEqual(rows.iloc[0]["snapshot_date"], "2026-12-02")
            self.assertEqual(summary["snapshot_policy"], "prior_eastern_calendar_day_post_game_snapshot_only")
            self.assertFalse(summary["four_factor_adjustments_included"])
            self.assertFalse(rows.iloc[0]["neutral_site"])
            self.assertEqual(summary["neutral_site_status_required"], True)
            self.assertIn("v1_hca_neutral_total_abs_error", rows.columns)
            self.assertIsNotNone(summary["v1_hca_neutral_total_mae"])
            self.assertIsNone(summary["v2_minus_v1_hca_neutral_total_mae_ci95_low"])
            self.assertEqual(rows.iloc[0]["hca_adjustment_points"], 0.0)
            self.assertEqual(summary["walk_forward_hca_adjusted_margin_mae"], summary["v1_margin_mae"])
            self.assertEqual(summary["paired_uncertainty_method"], "paired_target_date_block_bootstrap_percentile_95pct")
            self.assertIsNone(summary["v2_minus_v1_margin_mae_ci95_low"])
            self.assertAlmostEqual(summary["v2_interaction_margin_mae"], rows.iloc[0]["v2_margin_abs_error"])


    def test_date_block_bootstrap_reports_target_dates_and_fails_closed_single_date(self):
        from app.ratings_history import _date_block_bootstrap_mean_ci

        paired = _date_block_bootstrap_mean_ci(
            pd.Series([1.0, 1.0, 9.0, 9.0]),
            pd.Series(["2026-12-01", "2026-12-01", "2026-12-02", "2026-12-02"]),
            iterations=500,
            seed=7,
        )
        self.assertEqual(paired["games"], 4)
        self.assertEqual(paired["dates"], 2)
        self.assertEqual(paired["mean"], 5.0)
        self.assertIsNotNone(paired["ci_low"])
        self.assertIsNotNone(paired["ci_high"])

        single = _date_block_bootstrap_mean_ci(
            pd.Series([1.0, 2.0, 3.0]),
            pd.Series(["2026-12-01"] * 3),
            iterations=500,
            seed=7,
        )
        self.assertEqual(single["dates"], 1)
        self.assertIsNone(single["ci_low"])
        self.assertIsNone(single["ci_high"])


if __name__ == "__main__":
    unittest.main()

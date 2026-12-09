import tempfile
import unittest
import math
from pathlib import Path

import pandas as pd

from app.backtest import update_projection_history, evaluate_backtest


class BacktestTests(unittest.TestCase):
    def test_keeps_first_baseline_and_enriches_first_v2_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            history = root / "projection_history.csv"
            schedule = root / "schedule_history.csv"
            baseline = {
                "game_id": "10.0", "projected_margin_home": 5.0,
                "projected_total": 150.0, "model": "baseline",
                "projected_at_utc": "2026-12-03T12:00:00.123456Z",
            }
            update_projection_history(history, [baseline])
            v2_snapshot = {
                **baseline,
                "projected_margin_home": 9.0,
                "projected_total": 160.0,
                "projected_at_utc": "2026-12-03T18:00:00Z",
                "v2_projected_margin_home": 6.0,
                "v2_projected_total": 152.0,
                "v2_projected_home": 79.0,
                "v2_projected_away": 73.0,
                "v2_projected_pace": 68.0,
                "v2_model": "experimental",
            }
            update_projection_history(history, [v2_snapshot])
            later_v2 = {
                **v2_snapshot,
                "projected_at_utc": "2026-12-03T19:00:00Z",
                "v2_projected_margin_home": 10.0,
                "v2_projected_total": 160.0,
            }
            saved = update_projection_history(history, [later_v2])
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved.loc[0, "projected_margin_home"], 5.0)
            self.assertEqual(saved.loc[0, "projected_total"], 150.0)
            self.assertEqual(saved.loc[0, "v2_projected_margin_home"], 6.0)
            self.assertEqual(saved.loc[0, "v2_projected_total"], 152.0)
            self.assertEqual(saved.loc[0, "projected_at_utc"], "2026-12-03T12:00:00.123456Z")
            self.assertEqual(saved.loc[0, "v2_projected_at_utc"], "2026-12-03T18:00:00Z")

            pd.DataFrame([{
                "game_id": 10, "status": "final", "home_score": 80, "away_score": 72
            }]).to_csv(schedule, index=False)
            rows, summary = evaluate_backtest(schedule, history)
            self.assertEqual(summary["games"], 1)
            self.assertEqual(summary["status"], "INSUFFICIENT_SAMPLE")
            self.assertEqual(rows.iloc[0]["actual_margin_home"], 8)
            self.assertEqual(rows.iloc[0]["margin_error_home"], -3)
            self.assertEqual(rows.iloc[0]["total_error"], -2)
            self.assertEqual(summary["experimental_v2_games"], 1)
            self.assertEqual(summary["experimental_v2_margin_mae"], 2.0)
            self.assertEqual(summary["experimental_v2_total_mae"], 0.0)
            self.assertEqual(summary["v2_vs_v1_margin_mae_delta"], -1.0)
            self.assertEqual(summary["v2_vs_v1_total_mae_delta"], -2.0)
            self.assertTrue(summary["v2_comparison_is_paired"])


    def test_v3_hca_neutral_experiment_is_paired_and_excludes_unknown_venue(self):
        from app.backtest import evaluate_v3_hca_neutral_experiment
        rows = pd.DataFrame([
            {"neutral_site_pred": False, "projected_total": 150.0, "actual_total": 145.0,
             "projected_margin_home": 4.0, "actual_margin_home": 3.0},
            {"neutral_site_pred": True, "projected_total": 140.0, "actual_total": 142.0,
             "projected_margin_home": -2.0, "actual_margin_home": -1.0},
            {"neutral_site_pred": None, "projected_total": 150.0, "actual_total": 150.0,
             "projected_margin_home": 0.0, "actual_margin_home": 0.0},
        ])
        summary = evaluate_v3_hca_neutral_experiment(rows)
        self.assertEqual(summary["games"], 2)
        self.assertEqual(summary["non_neutral_games"], 1)
        self.assertEqual(summary["neutral_games"], 1)
        self.assertEqual(summary["v1_total_mae"], 3.5)
        self.assertEqual(summary["v3_total_mae"], 2.25)
        self.assertEqual(summary["v3_minus_v1_total_mae"], -1.25)
        self.assertEqual(summary["v1_margin_mae"], summary["v3_margin_mae"])
        self.assertEqual(summary["status"], "INSUFFICIENT_SAMPLE")

    def test_zero_zero_false_final_is_excluded_from_backtest_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            projections = root / "projections.csv"
            pd.DataFrame([
                {"game_id": "false-final", "status": "final", "home_score": 0, "away_score": 0},
                {"game_id": "real-final", "status": "final", "home_score": 80, "away_score": 70},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"game_id": "false-final", "projected_margin_home": 5, "projected_total": 150},
                {"game_id": "real-final", "projected_margin_home": 5, "projected_total": 150},
            ]).to_csv(projections, index=False)
            rows, summary = evaluate_backtest(schedule, projections)
            self.assertEqual(summary["games"], 1)
            self.assertEqual(rows.iloc[0]["game_id"], "real-final")

    def test_model_market_history_is_append_only_and_idempotent(self):
        from app.backtest import append_model_market_history
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "model_market_history.csv"
            first = {
                "game_id": "22", "date": "2026-12-03", "model_version": "original_baseline_v1",
                "book": "book-a", "period": "ft", "market": "spread", "side": "home",
                "line": -3.5, "odds": -110, "captured_at": "2026-12-03T18:00:00Z",
                "model_probability": 0.55, "expected_value_per_unit": 0.05,
            }
            append_model_market_history(history, [first])
            append_model_market_history(history, [first])
            later = {**first, "model_version": "experimental_interaction_v2",
                     "model_probability": 0.58, "captured_at": "2026-12-03T18:05:00Z"}
            saved = append_model_market_history(history, [later])
            self.assertEqual(len(saved), 2)
            self.assertEqual(set(saved["model_version"]), {
                "original_baseline_v1", "experimental_interaction_v2"
            })

    def test_build_model_comparison_keeps_only_pregame_and_marks_missing_v2(self):
        from app.backtest import build_model_comparison
        projections = [
            {
                "game_id": "1", "home_team": "Home", "away_team": "Away",
                "pregame_eligible": True, "projected_home": 80, "projected_away": 70,
                "projected_margin_home": 10, "projected_total": 150,
                "v2_projected_home": 79, "v2_projected_away": 71,
                "v2_projected_margin_home": 8, "v2_projected_total": 150,
            },
            {
                "game_id": "2", "home_team": "Live", "away_team": "Other",
                "pregame_eligible": False, "projected_margin_home": 4,
                "projected_total": 140,
            },
            {
                "game_id": "3", "home_team": "Missing", "away_team": "V2",
                "pregame_eligible": True, "projected_margin_home": 3,
                "projected_total": 145,
            },
        ]
        rows = build_model_comparison(projections, "2026-12-03T18:00:00Z")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows.iloc[0]["comparison_status"], "PAIRED")
        self.assertEqual(rows.iloc[0]["v2_minus_v1_margin"], -2)
        self.assertEqual(rows.iloc[1]["comparison_status"], "MISSING_V2")


    def test_backtest_diagnostics_are_segmented_and_keep_model_samples_separate(self):
        from app.backtest import build_backtest_diagnostics
        rows = pd.DataFrame([
            {
                "tip_time_pred": "11:00 AM ET", "projected_margin_home": 2.0,
                "projected_total": 130.0, "margin_error_home": 1.0, "total_error": -4.0,
                "v2_margin_error_home": 2.0, "v2_total_error": -6.0,
            },
            {
                "tip_time_pred": "2:00 PM ET", "projected_margin_home": -5.0,
                "projected_total": 145.0, "margin_error_home": -3.0, "total_error": 5.0,
                "v2_margin_error_home": None, "v2_total_error": None,
            },
            {
                "tip_time_pred": "8:00 PM ET", "projected_margin_home": 14.0,
                "projected_total": 170.0, "margin_error_home": 6.0, "total_error": 8.0,
                "v2_margin_error_home": 4.0, "v2_total_error": 7.0,
            },
        ])
        diagnostics = build_backtest_diagnostics(rows)
        v1_tip = diagnostics[
            (diagnostics["model_version"] == "original_baseline_v1")
            & (diagnostics["segment_type"] == "tip_time_bucket")
        ]
        self.assertEqual(set(v1_tip["segment"]), {"MORNING", "AFTERNOON", "EVENING"})
        self.assertEqual(set(v1_tip["games"]), {1})
        v2_tip = diagnostics[
            (diagnostics["model_version"] == "experimental_interaction_v2")
            & (diagnostics["segment_type"] == "tip_time_bucket")
        ]
        self.assertEqual(set(v2_tip["games"]), {1})
        morning = v1_tip[v1_tip["segment"] == "MORNING"].iloc[0]
        self.assertEqual(morning["margin_mae"], 1.0)
        self.assertEqual(morning["total_bias"], -4.0)
        self.assertEqual(morning["minimum_games_for_interpretation"], 30)

    def test_tip_time_buckets_parse_meridiem_and_11pm_correctly(self):
        from app.backtest import _tip_time_bucket
        cases = {
            "11:00 AM ET": "MORNING",
            "12:00 PM ET": "AFTERNOON",
            "4:59 PM ET": "AFTERNOON",
            "5:00 PM ET": "EVENING",
            "11:00 PM ET": "EVENING",
            "12:00 AM ET": "OVERNIGHT",
            "3:30 AM ET": "OVERNIGHT",
            "08:00": "MORNING",
            "20:00": "EVENING",
            "not a time": "UNKNOWN",
            "13:00 PM ET": "UNKNOWN",
        }
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertEqual(_tip_time_bucket(value), expected)

    def test_backtest_diagnostics_empty_input_is_schema_stable(self):
        from app.backtest import build_backtest_diagnostics
        result = build_backtest_diagnostics(pd.DataFrame())
        self.assertIn("model_version", result.columns)
        self.assertTrue(result.empty)


    def test_backtest_outliers_rank_actual_minus_projected_errors(self):
        from app.backtest import build_backtest_outliers
        rows = pd.DataFrame([
            {
                "game_id": "g1", "date_pred": "2026-12-03", "tip_time_pred": "7:00 PM ET",
                "home_team_pred": "Le Moyne", "away_team_pred": "Binghamton",
                "projected_margin_home": 1.7, "actual_margin_home": -1.0,
                "margin_error_home": 2.7, "projected_total": 149.1,
                "actual_total": 119.0, "total_error": 30.1,
                "v2_projected_margin_home": 1.6, "v2_margin_error_home": 2.6,
                "v2_projected_total": 146.6, "v2_total_error": 27.6,
                "source": "NCAA scoreboard",
            },
            {
                "game_id": "g2", "date_pred": "2026-12-03", "tip_time_pred": "8:00 PM ET",
                "home_team_pred": "Home B", "away_team_pred": "Away B",
                "projected_margin_home": 4.0, "actual_margin_home": 8.0,
                "margin_error_home": -4.0, "projected_total": 145.0,
                "actual_total": 150.0, "total_error": -5.0,
                "v2_projected_margin_home": 3.0, "v2_margin_error_home": -5.0,
                "v2_projected_total": 147.0, "v2_total_error": -3.0,
                "source": "NCAA scoreboard",
            },
        ])
        result = build_backtest_outliers(rows, limit_per_group=5)
        v1_total = result[
            (result["model_version"] == "original_baseline_v1")
            & (result["metric"] == "total")
        ].iloc[0]
        self.assertEqual(v1_total["game_id"], "g1")
        self.assertEqual(v1_total["matchup"], "Binghamton @ Le Moyne")
        self.assertEqual(v1_total["projected"], 149.1)
        self.assertEqual(v1_total["actual"], 119.0)
        self.assertEqual(v1_total["signed_error"], -30.1)
        self.assertEqual(v1_total["absolute_error"], 30.1)
        v1_margin = result[
            (result["model_version"] == "original_baseline_v1")
            & (result["metric"] == "margin")
            & (result["game_id"] == "g1")
        ].iloc[0]
        self.assertEqual(v1_margin["signed_error"], -2.7)
        v2_total = result[
            (result["model_version"] == "experimental_interaction_v2")
            & (result["metric"] == "total")
            & (result["game_id"] == "g1")
        ].iloc[0]
        self.assertEqual(v2_total["signed_error"], -27.6)

    def test_backtest_outliers_fall_back_when_result_metadata_is_pandas_na(self):
        from app.backtest import build_backtest_outliers
        rows = pd.DataFrame([{
            "game_id": "g-fallback", "date_result": pd.NA, "date_pred": "2026-12-03",
            "tip_time_result": pd.NA, "tip_time_pred": "7:00 PM ET",
            "home_team_result": pd.NA, "away_team_result": pd.NA,
            "home_team_pred": "Home U", "away_team_pred": "Away U",
            "projected_margin_home": 1.0, "actual_margin_home": 2.0,
            "margin_error_home": 1.0,
        }])
        result = build_backtest_outliers(rows, limit_per_group=1)
        v1_margin = result[
            (result["model_version"] == "original_baseline_v1")
            & (result["metric"] == "margin")
        ].iloc[0]
        self.assertEqual(v1_margin["matchup"], "Away U @ Home U")
        self.assertEqual(v1_margin["date"], "2026-12-03")
        self.assertEqual(v1_margin["tip_time"], "7:00 PM ET")

    def test_market_probability_scores_use_latest_pretip_quote_per_book(self):
        from app.backtest import evaluate_market_probability_history
        with tempfile.TemporaryDirectory() as tmp:
            history_path = Path(tmp) / "market_history.csv"
            game_start = "2026-12-05T00:00:00Z"
            rows = []

            def add(game_id, home, away, market, side, line, probability, book, captured, period="ft", home_line=None):
                rows.append({
                    "game_id": game_id, "date": game_start, "home_team": home, "away_team": away,
                    "book": book, "period": period, "market": market, "side": side,
                    "line": line, "home_handicap_line": home_line, "model_probability": probability,
                    "model_version": "original_baseline_v1", "captured_at": captured,
                })

            # Two books plus an earlier quote from Book A; latest pre-tip per book is used.
            add("provider-1", "Home U", "Away U", "spread", "home", -5.5, 0.60, "Book A", "2026-12-04T21:00:00Z", home_line=-5.5)
            add("provider-1", "Home U", "Away U", "spread", "home", -5.5, 0.70, "Book A", "2026-12-04T22:00:00Z", home_line=-5.5)
            add("provider-1", "Home U", "Away U", "spread", "home", -5.5, 0.72, "Book B", "2026-12-04T22:15:00Z", home_line=-5.5)
            add("provider-1", "Home U", "Away U", "spread", "home", -6.5, 0.80, "Book C", "2026-12-04T22:20:00Z", home_line=-6.5)
            add("provider-1", "Home U", "Away U", "total", "over", 145.5, 0.60, "Book A", "2026-12-04T22:00:00Z")
            add("provider-1", "Home U", "Away U", "moneyline", "home", None, 0.75, "Book A", "2026-12-04T22:00:00Z")
            add("provider-1", "Home U", "Away U", "team_total_home", "over", 75.5, 0.55, "Book A", "2026-12-04T22:00:00Z")
            add("provider-1", "Home U", "Away U", "team_total_away", "over", 75.5, 0.35, "Book A", "2026-12-04T22:00:00Z")
            # Post-tip and first-half quotes must not enter full-game settled scoring.
            add("provider-1", "Home U", "Away U", "spread", "home", -5.5, 0.99, "PostTip", "2026-12-05T00:01:00Z", home_line=-5.5)
            add("provider-1", "Home U", "Away U", "spread", "home", -2.5, 0.99, "Half", "2026-12-04T22:00:00Z", period="h1", home_line=-2.5)
            # Exact total line is a push and is excluded from Brier/log-loss.
            add("provider-2", "Push U", "Push Opp", "total", "over", 145.0, 0.60, "Book A", "2026-12-04T22:00:00Z")
            pd.DataFrame(rows).to_csv(history_path, index=False)

            results = pd.DataFrame([
                {
                    "game_id": "6651", "date_result": "12/04/2026",
                    "home_team_result": "Home U", "away_team_result": "Away U",
                    "home_score": 80, "away_score": 70,
                },
                {
                    "game_id": "6652", "date_result": "12/04/2026",
                    "home_team_result": "Push U", "away_team_result": "Push Opp",
                    "home_score": 75, "away_score": 70,
                },
            ])
            detail, summary = evaluate_market_probability_history(history_path, results)

        spread = detail[detail["market"] == "spread"].iloc[0]
        self.assertAlmostEqual(float(spread["model_probability"]), 0.71)
        self.assertEqual(float(spread["line"]), -5.5)
        self.assertEqual(int(spread["books"]), 2)
        self.assertEqual(spread["outcome"], 1)
        self.assertNotIn(0.99, detail["model_probability"].tolist())
        total = summary[summary["market"] == "total"].iloc[0]
        self.assertEqual(total["observations"], 1)
        self.assertEqual(total["pushes_excluded"], 1)
        self.assertAlmostEqual(float(total["brier_score"]), 0.16)
        self.assertAlmostEqual(float(total["log_loss"]), -math.log(0.60), places=5)
        self.assertEqual(total["status"], "INSUFFICIENT_SAMPLE")
        self.assertFalse(bool(total["parameter_fitting"]))

    def test_alternate_market_probability_scoring_is_separate_from_featured_lines(self):
        from app.backtest import evaluate_market_probability_history
        with tempfile.TemporaryDirectory() as tmp:
            history_path = Path(tmp) / "market_history.csv"
            rows = [
                {"game_id": "provider-1", "date": "2026-12-05T00:00:00Z",
                 "home_team": "Home U", "away_team": "Away U", "book": "Main Book",
                 "period": "ft", "market": "spread", "side": "home", "line": -5.5,
                 "home_handicap_line": -5.5, "model_probability": 0.70,
                 "model_version": "original_baseline_v1",
                 "captured_at": "2026-12-04T22:00:00Z", "is_alternate_line": False},
                {"game_id": "provider-1", "date": "2026-12-05T00:00:00Z",
                 "home_team": "Home U", "away_team": "Away U", "book": "Alt Book",
                 "period": "ft", "market": "spread", "side": "home", "line": -4.5,
                 "home_handicap_line": -4.5, "model_probability": 0.90,
                 "model_version": "original_baseline_v1",
                 "captured_at": "2026-12-04T22:05:00Z", "is_alternate_line": True},
            ]
            pd.DataFrame(rows).to_csv(history_path, index=False)
            results = pd.DataFrame([{
                "game_id": "6651", "date_result": "12/04/2026",
                "home_team_result": "Home U", "away_team_result": "Away U",
                "home_score": 80, "away_score": 70,
            }])
            main_detail, _ = evaluate_market_probability_history(history_path, results)
            alt_detail, alt_summary = evaluate_market_probability_history(
                history_path, results, market_variant="alternate"
            )
        self.assertEqual(len(main_detail), 1)
        self.assertEqual(float(main_detail.iloc[0]["line"]), -5.5)
        self.assertEqual(float(main_detail.iloc[0]["model_probability"]), 0.70)
        self.assertEqual(len(alt_detail), 1)
        self.assertEqual(float(alt_detail.iloc[0]["line"]), -4.5)
        self.assertEqual(float(alt_detail.iloc[0]["model_probability"]), 0.90)
        self.assertEqual(alt_detail.iloc[0]["market_variant"], "alternate")
        self.assertEqual(alt_summary.iloc[0]["market_variant"], "alternate")

    def test_legacy_featured_only_archive_is_not_mislabeled_as_alternate(self):
        from app.backtest import evaluate_market_probability_history
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy_market_history.csv"
            pd.DataFrame([{
                "game_id": "legacy-1", "date": "2026-12-05T00:00:00Z",
                "home_team": "Home U", "away_team": "Away U", "book": "Book",
                "period": "ft", "market": "spread", "side": "home", "line": -2.5,
                "model_probability": 0.6, "model_version": "original_baseline_v1",
                "captured_at": "2026-12-04T22:00:00Z",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "date_result": "12/04/2026", "home_team_result": "Home U",
                "away_team_result": "Away U", "home_score": 80, "away_score": 70,
            }])
            detail, summary = evaluate_market_probability_history(
                path, results, market_variant="alternate"
            )
        self.assertTrue(detail.empty)
        self.assertTrue(summary.empty)
        self.assertIn("market_variant", detail.columns)

    def test_market_probability_scoring_empty_history_is_schema_stable(self):
        from app.backtest import evaluate_market_probability_history
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.csv"
            detail, summary = evaluate_market_probability_history(path, pd.DataFrame())
        self.assertTrue(detail.empty)
        self.assertIn("model_probability", detail.columns)
        self.assertTrue(summary.empty)
        self.assertIn("brier_score", summary.columns)

    def test_backtest_outliers_empty_input_has_stable_columns(self):
        from app.backtest import build_backtest_outliers
        result = build_backtest_outliers(pd.DataFrame())
        self.assertTrue(result.empty)
        self.assertIn("absolute_error", result.columns)




    def test_paired_bootstrap_mean_ci_is_deterministic_and_marks_single_game_uncertainty(self):
        from app.backtest import _paired_bootstrap_mean_ci
        values = [1.0, -1.0, 3.0, 2.0]
        first = _paired_bootstrap_mean_ci(values, iterations=1000)
        second = _paired_bootstrap_mean_ci(values, iterations=1000)
        self.assertEqual(first, second)
        self.assertEqual(first["games"], 4)
        self.assertEqual(first["mean"], 1.25)
        self.assertLessEqual(first["ci_low"], first["mean"])
        self.assertGreaterEqual(first["ci_high"], first["mean"])
        single = _paired_bootstrap_mean_ci([2.5])
        self.assertEqual(single["games"], 1)
        self.assertIsNone(single["ci_low"])
        self.assertIsNone(single["ci_high"])


    def test_backtest_reports_v1_and_v2_winner_direction_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            projections = root / "projections.csv"
            pd.DataFrame([
                {"game_id": "1", "status": "final", "home_score": 80, "away_score": 70},
                {"game_id": "2", "status": "final", "home_score": 65, "away_score": 75},
                {"game_id": "3", "status": "final", "home_score": 60, "away_score": 70},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"game_id": "1", "projected_margin_home": 5, "projected_total": 150,
                 "v2_projected_margin_home": 1, "v2_projected_total": 149},
                {"game_id": "2", "projected_margin_home": -4, "projected_total": 140,
                 "v2_projected_margin_home": 3, "v2_projected_total": 141},
                {"game_id": "3", "projected_margin_home": 2, "projected_total": 130,
                 "v2_projected_margin_home": 1, "v2_projected_total": 131},
            ]).to_csv(projections, index=False)

            _, summary = evaluate_backtest(schedule, projections)
            self.assertEqual(summary["baseline_v1_winner_correct"], 2)
            self.assertEqual(summary["baseline_v1_winner_incorrect"], 1)
            self.assertEqual(summary["baseline_v1_winner_games"], 3)
            self.assertEqual(summary["baseline_v1_winner_accuracy_pct"], 66.67)
            self.assertEqual(summary["experimental_v2_winner_correct"], 1)
            self.assertEqual(summary["experimental_v2_winner_incorrect"], 2)
            self.assertEqual(summary["experimental_v2_winner_games"], 3)
            self.assertEqual(summary["experimental_v2_winner_accuracy_pct"], 33.33)




    def test_projection_history_preserves_multiple_v2_model_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "projection_history.csv"
            baseline = {
                "game_id": "42", "projected_margin_home": 3.0,
                "projected_total": 145.0, "projected_at_utc": "2026-12-04T10:00:00Z",
            }
            old = {
                **baseline, "v2_projected_margin_home": 2.0,
                "v2_projected_total": 144.0, "v2_model": "legacy_interaction_v2",
                "projected_at_utc": "2026-12-04T10:01:00Z",
            }
            update_projection_history(path, [old])
            new = {
                **baseline, "v2_projected_margin_home": 5.0,
                "v2_projected_total": 150.0,
                "v2_model": "v2_four_factor_matchup_prior_v1",
                "v2_home_four_factor_adjustment_per100": 1.2,
                "projected_at_utc": "2026-12-04T11:00:00Z",
            }
            saved = update_projection_history(path, [new])
            row = saved.iloc[0]
            self.assertEqual(row["projected_margin_home"], 3.0)
            self.assertEqual(row["v2_projected_margin_home"], 2.0)
            self.assertEqual(row["v2model_legacy_interaction_v2_projected_margin_home"], 2.0)
            self.assertEqual(row["v2model_v2_four_factor_matchup_prior_v1_projected_margin_home"], 5.0)
            self.assertEqual(row["v2model_v2_four_factor_matchup_prior_v1_projected_total"], 150.0)
            self.assertEqual(row["v2model_v2_four_factor_matchup_prior_v1_home_four_factor_adjustment_per100"], 1.2)

    def test_backtest_reports_versioned_v2_metrics_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            projections = root / "projections.csv"
            pd.DataFrame([
                {"game_id": "1", "status": "final", "home_score": 80, "away_score": 70},
                {"game_id": "2", "status": "final", "home_score": 65, "away_score": 75},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"game_id": "1", "projected_margin_home": 5, "projected_total": 150,
                 "v2_projected_margin_home": 4, "v2_projected_total": 149,
                 "v2model_legacy_interaction_v2_projected_margin_home": 4,
                 "v2model_legacy_interaction_v2_projected_total": 149,
                 "v2model_legacy_interaction_v2_model": "legacy_interaction_v2",
                 "v2model_v2_four_factor_matchup_prior_v1_projected_margin_home": 8,
                 "v2model_v2_four_factor_matchup_prior_v1_projected_total": 151,
                 "v2model_v2_four_factor_matchup_prior_v1_model": "v2_four_factor_matchup_prior_v1"},
                {"game_id": "2", "projected_margin_home": -4, "projected_total": 140,
                 "v2_projected_margin_home": -3, "v2_projected_total": 142,
                 "v2model_legacy_interaction_v2_projected_margin_home": -3,
                 "v2model_legacy_interaction_v2_projected_total": 142,
                 "v2model_legacy_interaction_v2_model": "legacy_interaction_v2",
                 "v2model_v2_four_factor_matchup_prior_v1_projected_margin_home": 2,
                 "v2model_v2_four_factor_matchup_prior_v1_projected_total": 145,
                 "v2model_v2_four_factor_matchup_prior_v1_model": "v2_four_factor_matchup_prior_v1"},
            ]).to_csv(projections, index=False)

            _, summary = evaluate_backtest(schedule, projections)
            self.assertEqual(summary["v2_version_legacy_interaction_v2_games"], 2)
            self.assertEqual(summary["v2_version_legacy_interaction_v2_winner_accuracy_pct"], 100.0)
            self.assertEqual(summary["v2_version_v2_four_factor_matchup_prior_v1_games"], 2)
            self.assertEqual(summary["v2_version_v2_four_factor_matchup_prior_v1_winner_accuracy_pct"], 50.0)
            self.assertEqual(summary["experimental_v2_latest_version"], "v2_four_factor_matchup_prior_v1")
            self.assertEqual(summary["experimental_v2_latest_version_games"], 2)
            self.assertEqual(summary["v2_vs_v1_margin_mae_delta_ci_games"], 2)
            self.assertIsNotNone(summary["v2_vs_v1_margin_mae_delta_ci95_low"])
            self.assertIsNotNone(summary["v2_vs_v1_margin_mae_delta_ci95_high"])
            self.assertEqual(summary["v2_vs_v1_total_mae_delta_ci_games"], 2)
            self.assertEqual(
                summary["v2_vs_v1_uncertainty_method"],
                "paired_game_bootstrap_percentile_95pct",
            )


    def test_diagnostics_use_each_v2_version_own_projection_bands(self):
        from app.backtest import build_backtest_diagnostics
        rows = pd.DataFrame([
            {
                "tip_time_pred": "8:00 PM ET",
                "projected_margin_home": 2.0, "projected_total": 145.0,
                "margin_error_home": 1.0, "total_error": 2.0,
                "v2model_v2_four_factor_matchup_prior_v1_projected_margin_home": 14.0,
                "v2model_v2_four_factor_matchup_prior_v1_projected_total": 170.0,
                "v2model_v2_four_factor_matchup_prior_v1_margin_error_home": 3.0,
                "v2model_v2_four_factor_matchup_prior_v1_total_error": 4.0,
                "v2model_v2_four_factor_matchup_prior_v1_model": "v2_four_factor_matchup_prior_v1",
            },
        ])
        diagnostics = build_backtest_diagnostics(rows)
        v2 = diagnostics[diagnostics["model_version"] == "v2_four_factor_matchup_prior_v1"]
        margin_band = v2[v2["segment_type"] == "absolute_projected_margin"]
        total_band = v2[v2["segment_type"] == "projected_total_band"]
        self.assertEqual(margin_band.iloc[0]["segment"], "12_PLUS")
        self.assertEqual(total_band.iloc[0]["segment"], "165_PLUS")
        self.assertEqual(int(margin_band.iloc[0]["games"]), 1)


    def test_outlier_review_includes_versioned_v2_misses(self):
        from app.backtest import build_backtest_outliers
        rows = pd.DataFrame([{
            "game_id": "99", "date_pred": "2026-12-04",
            "tip_time_pred": "7:00 PM ET", "home_team_pred": "Home",
            "away_team_pred": "Away", "source": "NCAA",
            "projected_margin_home": 2.0, "actual_margin_home": 10.0,
            "margin_error_home": -8.0, "projected_total": 150.0,
            "actual_total": 160.0, "total_error": -10.0,
            "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 14.0,
            "v2model_v2_four_factor_matchup_prior_v1_espn_projected_total": 170.0,
            "v2model_v2_four_factor_matchup_prior_v1_espn_margin_error_home": 4.0,
            "v2model_v2_four_factor_matchup_prior_v1_espn_total_error": 10.0,
            "v2model_v2_four_factor_matchup_prior_v1_espn_model": "v2_four_factor_matchup_prior_v1_espn",
        }])
        outliers = build_backtest_outliers(rows)
        v2 = outliers[outliers["model_version"] == "v2_four_factor_matchup_prior_v1_espn"]
        self.assertEqual(set(v2["metric"]), {"margin", "total"})
        total = v2[v2["metric"] == "total"].iloc[0]
        self.assertEqual(total["projected"], 170.0)
        self.assertEqual(total["actual"], 160.0)
        self.assertEqual(total["signed_error"], -10.0)

    def test_backtest_excludes_post_tip_and_non_pregame_predictions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            projections = root / "projections.csv"
            pd.DataFrame([
                {"game_id": "pre", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "status": "final", "home_score": 80, "away_score": 70},
                {"game_id": "post", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "status": "final", "home_score": 90, "away_score": 80},
                {"game_id": "flagged", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "status": "final", "home_score": 75, "away_score": 70},
                {"game_id": "v2post", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "status": "final", "home_score": 78, "away_score": 72},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"game_id": "pre", "projected_margin_home": 5, "projected_total": 145,
                 "projected_at_utc": "2026-12-04T22:00:00Z", "pregame_eligible": True,
                 "v2_projected_margin_home": 4, "v2_projected_total": 144,
                 "v2_projected_at_utc": "2026-12-04T22:30:00Z", "v2_model": "v2-test"},
                {"game_id": "post", "projected_margin_home": 5, "projected_total": 145,
                 "projected_at_utc": "2026-12-04T23:30:00Z", "pregame_eligible": True},
                {"game_id": "flagged", "projected_margin_home": 5, "projected_total": 145,
                 "projected_at_utc": "2026-12-04T22:00:00Z", "pregame_eligible": False},
                {"game_id": "v2post", "projected_margin_home": 5, "projected_total": 145,
                 "projected_at_utc": "2026-12-04T22:00:00Z", "pregame_eligible": True,
                 "v2_projected_margin_home": 4, "v2_projected_total": 144,
                 "v2_projected_at_utc": "2026-12-04T23:30:00Z", "v2_model": "v2-test"},
            ]).to_csv(projections, index=False)

            rows, summary = evaluate_backtest(schedule, projections)
            self.assertEqual(set(rows["game_id"]), {"pre", "v2post"})
            self.assertEqual(summary["games"], 2)
            self.assertTrue(summary["pregame_filter_applied"])
            self.assertEqual(summary["post_tip_v1_rows_excluded"], 1)
            self.assertEqual(summary["pregame_rows_excluded"], 2)
            self.assertEqual(summary["experimental_v2_games"], 1)


    def test_selective_winner_accuracy_reports_coverage_and_separates_v2_versions(self):
        from app.backtest import build_selective_winner_accuracy_diagnostics
        rows = pd.DataFrame([
            {"projected_margin_home": 12, "v2_projected_margin_home": 8,
             "v2_model": "v2_alpha", "v3_projected_margin_home": 12, "actual_margin_home": 5},
            {"projected_margin_home": 2, "v2_projected_margin_home": -2,
             "v2_model": "v2_beta", "v3_projected_margin_home": 2, "actual_margin_home": -4},
            {"projected_margin_home": -9, "v2_projected_margin_home": -7,
             "v2_model": "v2_alpha", "v3_projected_margin_home": -9, "actual_margin_home": -3},
            {"projected_margin_home": 0, "v2_projected_margin_home": 0,
             "v2_model": "v2_beta", "v3_projected_margin_home": 0, "actual_margin_home": 0},
        ])
        result = build_selective_winner_accuracy_diagnostics(rows)
        v1_all = result[(result.model_version == "original_baseline_v1")
                        & (result.minimum_absolute_projected_margin == 0)].iloc[0]
        self.assertEqual(v1_all.games, 3)
        self.assertEqual(v1_all.winner_accuracy_pct, 66.67)
        v2_alpha = result[(result.model_version == "v2_alpha")
                          & (result.minimum_absolute_projected_margin == 0)].iloc[0]
        self.assertEqual(v2_alpha.games, 2)
        self.assertEqual(v2_alpha.winner_accuracy_pct, 100.0)
        self.assertEqual(v2_alpha.status, "INSUFFICIENT_SAMPLE")
        self.assertFalse(bool(v2_alpha.target_reached))
        self.assertIn("coverage_pct", result.columns)
        self.assertIn("band_upper_margin_exclusive", result.columns)
        band = result[(result.model_version == "original_baseline_v1")
                      & (result.diagnostic_type == "margin_band")
                      & (result.confidence_band == "0-3")].iloc[0]
        self.assertEqual(band.games, 1)
        v3_all = result[(result.model_version == "experimental_v3_hca_neutral")
                        & (result.minimum_absolute_projected_margin == 0)].iloc[0]
        self.assertEqual(v3_all.winner_accuracy_pct, v1_all.winner_accuracy_pct)
        self.assertTrue(bool(v3_all.winner_projection_equivalent_to_v1))


    def test_selective_winner_accuracy_empty_input_is_schema_stable(self):
        from app.backtest import build_selective_winner_accuracy_diagnostics
        result = build_selective_winner_accuracy_diagnostics(pd.DataFrame())
        self.assertTrue(result.empty)
        self.assertIn("target_reached", result.columns)



    def test_market_favorite_benchmark_uses_paired_no_vig_pregame_quotes_once_per_game(self):
        from app.backtest import evaluate_market_favorite_accuracy
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "1", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home One", "away_team": "Away One",
                 "side": "home", "odds": -150, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:00:00Z"},
                {"game_id": "1", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home One", "away_team": "Away One",
                 "side": "away", "odds": 130, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:00:00Z"},
                {"game_id": "1", "book": "B", "period": "ft", "market": "moneyline",
                 "home_team": "Home One", "away_team": "Away One",
                 "side": "home", "odds": -140, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:05:00Z"},
                {"game_id": "1", "book": "B", "period": "ft", "market": "moneyline",
                 "home_team": "Home One", "away_team": "Away One",
                 "side": "away", "odds": 120, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:05:00Z"},
                {"game_id": "2", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home Two", "away_team": "Away Two",
                 "side": "home", "odds": 130, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:00:00Z"},
                {"game_id": "2", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home Two", "away_team": "Away Two",
                 "side": "away", "odds": -150, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T22:00:00Z"},
                {"game_id": "3", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home Three", "away_team": "Away Three",
                 "side": "home", "odds": -150, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T23:30:00Z"},
                {"game_id": "3", "book": "A", "period": "ft", "market": "moneyline",
                 "home_team": "Home Three", "away_team": "Away Three",
                 "side": "away", "odds": 130, "odds_format": "american",
                 "date": "2026-12-01T23:00:00Z", "captured_at": "2026-12-01T23:30:00Z"},
            ]).to_csv(path, index=False)
            results = pd.DataFrame([
                {"game_id": "1", "status": "final", "home_score": 80, "away_score": 70,
                 "home_team": "Home One", "away_team": "Away One"},
                {"game_id": "2", "status": "final", "home_score": 70, "away_score": 80,
                 "home_team": "Home Two", "away_team": "Away Two"},
                {"game_id": "3", "status": "final", "home_score": 80, "away_score": 70,
                 "home_team": "Home Three", "away_team": "Away Three"},
            ])
            detail, summary = evaluate_market_favorite_accuracy(path, results)
            self.assertEqual(len(detail), 2)
            self.assertEqual(set(detail["market_favorite"]), {"home", "away"})
            self.assertEqual(int(summary.iloc[0]["games"]), 2)
            self.assertEqual(int(summary.iloc[0]["favorites_won"]), 2)
            self.assertEqual(float(summary.iloc[0]["favorite_accuracy_pct"]), 100.0)
            self.assertEqual(int(summary.iloc[0]["post_tip_quotes_excluded"]), 2)


    def test_market_favorite_uses_historical_snapshot_time_not_quote_update_time(self):
        from app.backtest import evaluate_market_favorite_accuracy
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            rows = []
            for side, odds in (("home", -150), ("away", 130)):
                rows.append({
                    "game_id": "1", "book": "A", "period": "ft", "market": "moneyline",
                    "home_team": "Home", "away_team": "Away", "side": side,
                    "odds": odds, "odds_format": "american",
                    "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T18:00:00Z",
                    "historical_snapshot_at": "2026-12-08T19:55:00Z",
                })
                # A post-tip archive snapshot must not replace the last valid
                # pregame snapshot even though the bookmaker quote update time
                # itself predates tip-off.
                rows.append({
                    "game_id": "1", "book": "A", "period": "ft", "market": "moneyline",
                    "home_team": "Home", "away_team": "Away", "side": side,
                    "odds": odds, "odds_format": "american",
                    "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T18:00:00Z",
                    "historical_snapshot_at": "2026-12-08T20:00:00Z",
                })
            pd.DataFrame(rows).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "1", "status": "final", "home_score": 80, "away_score": 70,
                "home_team": "Home", "away_team": "Away", "date": "12/08/2026",
            }])
            detail, summary = evaluate_market_favorite_accuracy(path, results)

        self.assertEqual(len(detail), 1)
        self.assertEqual(
            detail.iloc[0]["latest_pregame_capture_utc"],
            "2026-12-08T19:55:00+00:00",
        )
        self.assertEqual(
            detail.iloc[0]["latest_provider_quote_update_utc"],
            "2026-12-08T18:00:00+00:00",
        )
        self.assertEqual(int(summary.iloc[0]["post_tip_quotes_excluded"]), 2)


    def test_market_favorite_benchmark_matches_cross_provider_ids_by_event_and_infers_legacy_format(self):
        from app.backtest import evaluate_market_favorite_accuracy
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "hoops-101", "book": "A", "period": "ft", "market": "moneyline",
                 "side": "home", "odds": 1.50, "odds_format": "", "source": "HoopsAPI",
                 "date": "2026-12-03T23:00:00Z", "captured_at": "2026-12-03T22:00:00Z",
                 "home_team": "Indiana", "away_team": "Western Illinois"},
                {"game_id": "hoops-101", "book": "A", "period": "ft", "market": "moneyline",
                 "side": "away", "odds": 2.70, "odds_format": "", "source": "HoopsAPI",
                 "date": "2026-12-03T23:00:00Z", "captured_at": "2026-12-03T22:00:00Z",
                 "home_team": "Indiana", "away_team": "Western Illinois"},
                {"game_id": "hoops-101", "book": "", "period": "ft", "market": "moneyline",
                 "side": "home", "odds": 1.40, "odds_format": "", "source": "HoopsAPI",
                 "date": "2026-12-03T23:00:00Z", "captured_at": "2026-12-03T22:00:00Z",
                 "home_team": "Indiana", "away_team": "Western Illinois"},
                {"game_id": "hoops-101", "book": "", "period": "ft", "market": "moneyline",
                 "side": "away", "odds": 2.80, "odds_format": "", "source": "HoopsAPI",
                 "date": "2026-12-03T23:00:00Z", "captured_at": "2026-12-03T22:00:00Z",
                 "home_team": "Indiana", "away_team": "Western Illinois"},
            ]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "espn:game-101", "status": "final",
                "home_score": 88, "away_score": 57,
                "home_team_result": "Indiana", "away_team_result": "Western Ill.",
                "date_result": "12/03/2026",
            }])
            detail, summary = evaluate_market_favorite_accuracy(path, results)
        self.assertEqual(len(detail), 1)
        self.assertEqual(detail.iloc[0]["game_id"], "espn:game-101")
        self.assertEqual(detail.iloc[0]["market_source_game_id"], "hoops-101")
        self.assertEqual(detail.iloc[0]["market_match_basis"], "date_home_away_unordered")
        self.assertEqual(detail.iloc[0]["market_favorite"], "home")
        self.assertEqual(int(summary.iloc[0]["games_matched_by_date_home_away"]), 1)
        self.assertEqual(int(summary.iloc[0]["missing_book_rows"]), 2)


    def test_paired_market_winner_comparison_uses_identical_games_and_reports_discordance(self):
        from app.backtest import build_paired_market_winner_comparison
        rows = pd.DataFrame([
            {"game_id": "1", "actual_margin_home": 8, "projected_margin_home": 5,
             "v2_projected_margin_home": 3, "v2_model": "v2_test"},
            {"game_id": "2", "actual_margin_home": -4, "projected_margin_home": 2,
             "v2_projected_margin_home": -2, "v2_model": "v2_test"},
            {"game_id": "3", "actual_margin_home": 6, "projected_margin_home": -1,
             "v2_projected_margin_home": 4, "v2_model": "v2_test"},
            {"game_id": "4", "actual_margin_home": 3, "projected_margin_home": 2,
             "v2_projected_margin_home": 2, "v2_model": "v2_test"},
        ])
        market = pd.DataFrame([
            {"game_id": "1", "favorite_won": 1, "market_favorite": "home"},
            {"game_id": "2", "favorite_won": 1, "market_favorite": "away"},
            {"game_id": "3", "favorite_won": 0, "market_favorite": "away"},
        ])
        result = build_paired_market_winner_comparison(rows, market)
        v1 = result[result["model_version"] == "original_baseline_v1"].iloc[0]
        v2 = result[result["model_version"] == "V2:v2_test"].iloc[0]
        self.assertEqual(int(v1["paired_games"]), 3)
        self.assertEqual(int(v2["paired_games"]), 3)
        self.assertEqual(int(v1["model_wins"]), 1)
        self.assertEqual(int(v1["market_favorite_wins"]), 2)
        self.assertEqual(int(v1["model_only_correct"]), 0)
        self.assertEqual(int(v1["market_only_correct"]), 1)
        self.assertEqual(int(v2["model_wins"]), 3)
        self.assertEqual(int(v2["market_favorite_wins"]), 2)

    def test_80_percent_target_requires_wilson_lower_bound_to_clear_80(self):
        from app.backtest import build_selective_winner_accuracy_diagnostics
        rows = []
        for game in range(100):
            rows.append({
                "projected_margin_home": 5.0,
                "actual_margin_home": 10.0 if game < 90 else -10.0,
            })
        result = build_selective_winner_accuracy_diagnostics(pd.DataFrame(rows))
        row = result[(result.model_version == "original_baseline_v1")
                     & (result.minimum_absolute_projected_margin == 0)].iloc[0]
        self.assertEqual(row.games, 100)
        self.assertEqual(row.winner_accuracy_pct, 90.0)
        self.assertGreaterEqual(row.winner_accuracy_ci95_low_pct, 80.0)
        self.assertTrue(bool(row.target_reached))

        for game in range(100):
            rows[game]["actual_margin_home"] = 10.0 if game < 80 else -10.0
        result = build_selective_winner_accuracy_diagnostics(pd.DataFrame(rows))
        row = result[(result.model_version == "original_baseline_v1")
                     & (result.minimum_absolute_projected_margin == 0)].iloc[0]
        self.assertEqual(row.winner_accuracy_pct, 80.0)
        self.assertLess(row.winner_accuracy_ci95_low_pct, 80.0)
        self.assertFalse(bool(row.target_reached))


    def test_paired_market_winner_comparison_reports_paired_uncertainty(self):
        from app.backtest import build_paired_market_winner_comparison

        # Model wins 3/4; market wins 2/4. Two games are discordant.
        rows = pd.DataFrame([
            {"game_id": "1", "actual_margin_home": 5, "projected_margin_home": 2},
            {"game_id": "2", "actual_margin_home": -4, "projected_margin_home": 3},
            {"game_id": "3", "actual_margin_home": 6, "projected_margin_home": 1},
            {"game_id": "4", "actual_margin_home": -2, "projected_margin_home": -3},
        ])
        market = pd.DataFrame([
            {"game_id": "1", "favorite_won": 1, "market_favorite": "home"},
            {"game_id": "2", "favorite_won": 0, "market_favorite": "home"},
            {"game_id": "3", "favorite_won": 1, "market_favorite": "away"},
            {"game_id": "4", "favorite_won": 0, "market_favorite": "away"},
        ])
        result = build_paired_market_winner_comparison(rows, market)
        row = result.iloc[0]
        self.assertEqual(int(row["paired_games"]), 4)
        self.assertEqual(int(row["model_only_correct"]), 1)
        self.assertEqual(int(row["market_only_correct"]), 0)
        self.assertEqual(float(row["model_minus_market_accuracy_pp"]), 25.0)
        self.assertLessEqual(float(row["paired_accuracy_delta_ci95_low_pp"]), 25.0)
        self.assertGreaterEqual(float(row["paired_accuracy_delta_ci95_high_pp"]), 25.0)
        self.assertEqual(float(row["mcnemar_exact_p_value"]), 1.0)

    def test_paired_market_winner_comparison_no_discordance_has_neutral_exact_p(self):
        from app.backtest import build_paired_market_winner_comparison

        rows = pd.DataFrame([
            {"game_id": str(i), "actual_margin_home": 4, "projected_margin_home": 2}
            for i in range(3)
        ])
        market = pd.DataFrame([
            {"game_id": str(i), "favorite_won": 1, "market_favorite": "home"}
            for i in range(3)
        ])
        result = build_paired_market_winner_comparison(rows, market)
        self.assertEqual(float(result.iloc[0]["mcnemar_exact_p_value"]), 1.0)
        self.assertEqual(float(result.iloc[0]["paired_accuracy_delta_ci95_low_pp"]), 0.0)
        self.assertEqual(float(result.iloc[0]["paired_accuracy_delta_ci95_high_pp"]), 0.0)



    def test_chronological_winner_confidence_bands_are_time_ordered_and_sample_gated(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = []
        for index in range(24):
            game_date = "2026-11-01" if index < 12 else "2026-12-01"
            rows.append({
                "game_id": f"g{index:02d}",
                "date_result": game_date,
                "tip_time_result": "20:00",
                "projected_at_utc": f"{game_date}T18:00:00Z",
                "projected_margin_home": 4.0 if index % 2 == 0 else -4.0,
                "actual_margin_home": 3.0 if index % 2 == 0 else -2.0,
                "v2model_alpha_projected_at_utc": f"{game_date}T18:30:00Z",
                "v2model_alpha_projected_margin_home": 3.5 if index % 2 == 0 else -3.5,
                "v2model_alpha_model": "alpha",
            })
        result = build_chronological_winner_confidence_bands(pd.DataFrame(rows), minimum_sample=10)
        monthly = result[(result["period_type"] == "monthly")
                         & (result["model_version"] == "original_baseline_v1")]
        expanding = result[(result["period_type"] == "expanding_to_date")
                           & (result["model_version"] == "original_baseline_v1")]
        self.assertEqual(set(monthly["period"]), {"2026-11", "2026-12"})
        self.assertEqual(set(expanding["period"]), {"2026-11", "2026-12"})
        self.assertTrue(monthly["wilson_95_low_pct"].le(monthly["winner_accuracy_pct"]).all())
        self.assertTrue(monthly["wilson_95_high_pct"].ge(monthly["winner_accuracy_pct"]).all())
        self.assertTrue(monthly["status"].eq("REVIEW_ONLY").all())
        self.assertIn("V2:alpha", set(result["model_version"]))
        self.assertTrue(result["projection_timestamp_column"].notna().all())

    def test_chronological_winner_confidence_bands_exclude_missing_and_post_tip_model_snapshots(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = pd.DataFrame([
            {"game_id": "1", "date_result": "2026-12-01", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-01T18:00:00Z", "projected_margin_home": 4,
             "actual_margin_home": 3, "v2model_alpha_projected_at_utc": "2026-12-01T18:00:00Z",
             "v2model_alpha_projected_margin_home": 4, "v2model_alpha_model": "alpha"},
            {"game_id": "2", "date_result": "2026-12-01", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-02T02:00:00Z", "projected_margin_home": -4,
             "actual_margin_home": -3, "v2model_alpha_projected_at_utc": "2026-12-01T19:00:00Z",
             "v2model_alpha_projected_margin_home": -4, "v2model_alpha_model": "alpha"},
            {"game_id": "3", "date_result": "2026-12-01", "tip_time_result": "20:00",
             "projected_at_utc": "", "projected_margin_home": 3,
             "actual_margin_home": 2, "v2model_alpha_projected_at_utc": "2026-12-02T02:00:00Z",
             "v2model_alpha_projected_margin_home": 3, "v2model_alpha_model": "alpha"},
        ])
        result = build_chronological_winner_confidence_bands(rows, minimum_sample=1)
        monthly = result[result["period_type"] == "monthly"]
        games = monthly.groupby("model_version")["games"].sum().to_dict()
        self.assertEqual(games["original_baseline_v1"], 1)
        self.assertEqual(games["V2:alpha"], 2)

    def test_chronological_winner_confidence_bands_empty_input_is_stable(self):
        from app.backtest import build_chronological_winner_confidence_bands
        result = build_chronological_winner_confidence_bands(pd.DataFrame())
        self.assertTrue(result.empty)
        self.assertIn("wilson_95_low_pct", result.columns)

    def test_paired_market_winner_comparison_keeps_each_namespaced_v2_version_separate(self):
        from app.backtest import build_paired_market_winner_comparison

        rows = pd.DataFrame([
            {
                "game_id": "1", "actual_margin_home": 8, "projected_margin_home": 5,
                "v2model_alpha_projected_margin_home": 4, "v2model_alpha_model": "alpha",
                "v2model_beta_projected_margin_home": -3, "v2model_beta_model": "beta",
            },
            {
                "game_id": "2", "actual_margin_home": -4, "projected_margin_home": 2,
                "v2model_alpha_projected_margin_home": -2, "v2model_alpha_model": "alpha",
                "v2model_beta_projected_margin_home": 3, "v2model_beta_model": "beta",
            },
            {
                "game_id": "3", "actual_margin_home": 6, "projected_margin_home": -1,
                "v2model_alpha_projected_margin_home": 4, "v2model_alpha_model": "alpha",
                "v2model_beta_projected_margin_home": 2, "v2model_beta_model": "beta",
            },
            {
                "game_id": "4", "actual_margin_home": -2, "projected_margin_home": -3,
                "v2model_alpha_projected_margin_home": None, "v2model_alpha_model": None,
                "v2model_beta_projected_margin_home": -1, "v2model_beta_model": "beta",
            },
        ])
        market = pd.DataFrame([
            {"game_id": str(i), "favorite_won": int(i != 2), "market_favorite": "home"}
            for i in range(1, 5)
        ])

        result = build_paired_market_winner_comparison(rows, market)
        self.assertEqual(
            set(result["model_version"]),
            {"original_baseline_v1", "V2:alpha", "V2:beta"},
        )
        alpha = result[result.model_version == "V2:alpha"].iloc[0]
        beta = result[result.model_version == "V2:beta"].iloc[0]
        self.assertEqual(int(alpha.paired_games), 3)
        self.assertEqual(int(beta.paired_games), 4)



    def test_chronological_confidence_band_edges_and_ties(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = [
            {"game_id": "a", "date_result": "2026-12-01", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-01T18:00:00Z", "projected_margin_home": 3.0, "actual_margin_home": 4.0},
            {"game_id": "b", "date_result": "2026-12-02", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-02T18:00:00Z", "projected_margin_home": 5.0, "actual_margin_home": 2.0},
            {"game_id": "c", "date_result": "2026-12-03", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-03T18:00:00Z", "projected_margin_home": 7.0, "actual_margin_home": 2.0},
            {"game_id": "d", "date_result": "2026-12-04", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-04T18:00:00Z", "projected_margin_home": 10.0, "actual_margin_home": 2.0},
            {"game_id": "tie", "date_result": "2026-12-05", "tip_time_result": "20:00",
             "projected_at_utc": "2026-12-05T18:00:00Z", "projected_margin_home": 4.0, "actual_margin_home": 0.0},
        ]
        result = build_chronological_winner_confidence_bands(pd.DataFrame(rows), minimum_sample=1)
        monthly = result[result["period_type"] == "monthly"]
        self.assertEqual(int(monthly["games"].sum()), 4)
        bands = dict(zip(monthly["confidence_band"], monthly["games"]))
        self.assertEqual(bands, {"3-5": 1, "5-7": 1, "7-10": 1, "10+": 1})

    def test_chronological_confidence_bands_keep_v2_versions_separate(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = []
        for index in range(4):
            rows.append({
                "game_id": str(index), "date_result": f"2026-12-0{index+1}",
                "tip_time_result": "20:00",
                "projected_at_utc": f"2026-12-0{index+1}T18:00:00Z",
                "actual_margin_home": 5 if index % 2 == 0 else -5,
                "projected_margin_home": 4 if index % 2 == 0 else -4,
                "v2model_alpha_projected_at_utc": f"2026-12-0{index+1}T18:00:00Z",
                "v2model_alpha_projected_margin_home": 3 if index < 3 else None,
                "v2model_alpha_model": "alpha",
                "v2model_beta_projected_at_utc": f"2026-12-0{index+1}T18:00:00Z",
                "v2model_beta_projected_margin_home": -3 if index < 2 else 3,
                "v2model_beta_model": "beta",
            })
        result = build_chronological_winner_confidence_bands(pd.DataFrame(rows), minimum_sample=1)
        monthly = result[result["period_type"] == "monthly"]
        counts = monthly.groupby("model_version")["games"].sum().to_dict()
        self.assertEqual(counts["original_baseline_v1"], 4)
        self.assertEqual(counts["V2:alpha"], 3)
        self.assertEqual(counts["V2:beta"], 4)


    def test_market_favorite_benchmark_corrects_reversed_provider_home_away_orientation(self):
        from app.backtest import evaluate_market_favorite_accuracy
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "provider-77", "book": "A", "period": "ft", "market": "moneyline",
                 "side": "home", "odds": 2.0, "odds_format": "decimal",
                 "date": "2026-12-05T23:00:00Z", "captured_at": "2026-12-05T22:00:00Z",
                 "home_team": "Arizona St.", "away_team": "Oklahoma"},
                {"game_id": "provider-77", "book": "A", "period": "ft", "market": "moneyline",
                 "side": "away", "odds": 1.5, "odds_format": "decimal",
                 "date": "2026-12-05T23:00:00Z", "captured_at": "2026-12-05T22:00:00Z",
                 "home_team": "Arizona St.", "away_team": "Oklahoma"},
            ]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "ncaa-77", "status": "final",
                "home_score": 80, "away_score": 70,
                "home_team_result": "Oklahoma", "away_team_result": "Arizona State",
                "date_result": "12/05/2026",
            }])
            detail, summary = evaluate_market_favorite_accuracy(path, results)
        self.assertEqual(len(detail), 1)
        self.assertTrue(bool(detail.iloc[0]["market_orientation_reversed"]))
        self.assertEqual(detail.iloc[0]["market_favorite"], "home")
        self.assertAlmostEqual(float(detail.iloc[0]["median_home_no_vig_probability"]), 0.571429, places=5)
        self.assertEqual(int(summary.iloc[0]["games_with_reversed_market_orientation"]), 1)

    def test_identical_game_v1_v2_market_comparison_uses_one_common_cohort(self):
        from app.backtest import build_identical_game_v1_v2_market_comparison
        rows = pd.DataFrame([
            {"game_id": "g1", "actual_margin_home": 5, "projected_margin_home": 2,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 3},
            {"game_id": "g2", "actual_margin_home": -3, "projected_margin_home": -1,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 2},
            {"game_id": "g3", "actual_margin_home": 8, "projected_margin_home": -4,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 9},
            {"game_id": "g4", "actual_margin_home": -2, "projected_margin_home": 5,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": -1},
            {"game_id": "g5", "actual_margin_home": 4, "projected_margin_home": 3,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 4},
        ])
        market = pd.DataFrame([
            {"game_id": "g1", "favorite_won": 1},
            {"game_id": "g2", "favorite_won": 1},
            {"game_id": "g3", "favorite_won": 0},
            {"game_id": "g4", "favorite_won": 1},
            {"game_id": "g5", "favorite_won": 1},
            {"game_id": "not-in-model", "favorite_won": 1},
        ])
        result = build_identical_game_v1_v2_market_comparison(
            rows, market, minimum_sample=1, bootstrap_iterations=200, seed=11
        )
        self.assertEqual(int(result.iloc[0]["paired_games"]), 5)
        self.assertEqual(float(result.iloc[0]["v1_accuracy_pct"]), 60.0)
        self.assertEqual(float(result.iloc[0]["v2_accuracy_pct"]), 80.0)
        self.assertEqual(float(result.iloc[0]["market_favorite_accuracy_pct"]), 80.0)
        self.assertEqual(float(result.iloc[0]["v2_minus_v1_accuracy_pp"]), 20.0)



    def test_moneyline_probability_history_inverts_reversed_provider_orientation(self):
        from app.backtest import evaluate_market_probability_history
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            pd.DataFrame([{
                "game_id": "provider-77", "date": "2026-12-05T23:00:00Z",
                "captured_at": "2026-12-05T22:00:00Z",
                "home_team": "Arizona St.", "away_team": "Oklahoma",
                "book": "A", "period": "ft", "market": "moneyline", "side": "home",
                "model_probability": 0.30, "model_version": "v1",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "ncaa-77", "date_result": "12/05/2026",
                "home_team_result": "Oklahoma", "away_team_result": "Arizona State",
                "home_score": 80, "away_score": 70,
            }])
            detail, summary = evaluate_market_probability_history(path, results)

        self.assertEqual(len(detail), 1)
        self.assertTrue(bool(detail.iloc[0]["orientation_reversed"]))
        self.assertAlmostEqual(float(detail.iloc[0]["model_probability"]), 0.70, places=6)
        self.assertEqual(float(detail.iloc[0]["outcome"]), 1.0)



    def test_identical_game_comparison_reports_cohort_coverage(self):
        from app.backtest import build_identical_game_v1_v2_market_comparison
        rows = pd.DataFrame([
            {"game_id": f"g{i}", "actual_margin_home": 5 if i % 2 else -3,
             "projected_margin_home": 2,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 3}
            for i in range(1, 6)
        ])
        market = pd.DataFrame([
            {"game_id": f"g{i}", "favorite_won": 1} for i in range(1, 6)
        ] + [{"game_id": "market-only", "favorite_won": 1}])
        result = build_identical_game_v1_v2_market_comparison(
            rows, market, minimum_sample=1, bootstrap_iterations=100, seed=11
        )
        row = result.iloc[0]
        self.assertEqual(int(row["paired_games"]), 5)
        self.assertEqual(int(row["eligible_v1_v2_games"]), 5)
        self.assertEqual(int(row["market_favorite_games"]), 6)
        self.assertEqual(int(row["model_games_without_market"]), 0)
        self.assertEqual(int(row["market_games_without_models"]), 1)
        self.assertEqual(float(row["model_to_market_match_pct"]), 100.0)
        self.assertAlmostEqual(float(row["market_to_model_match_pct"]), 83.33, places=2)

    def test_identical_game_comparison_reports_no_overlap_instead_of_silent_empty(self):
        from app.backtest import build_identical_game_v1_v2_market_comparison
        rows = pd.DataFrame([
            {"game_id": "g1", "actual_margin_home": 5, "projected_margin_home": 2,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 3},
            {"game_id": "g2", "actual_margin_home": -3, "projected_margin_home": -1,
             "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": -2},
        ])
        market = pd.DataFrame(columns=["game_id", "favorite_won"])
        result = build_identical_game_v1_v2_market_comparison(rows, market, minimum_sample=1)
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["status"], "NO_IDENTICAL_GAMES")
        self.assertEqual(int(result.iloc[0]["eligible_v1_v2_games"]), 2)
        self.assertEqual(int(result.iloc[0]["market_favorite_games"]), 0)
        self.assertEqual(int(result.iloc[0]["model_games_without_market"]), 2)
        self.assertEqual(float(result.iloc[0]["model_to_market_match_pct"]), 0.0)



    def test_chronological_winner_confidence_bands_add_date_block_intervals(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = []
        for day_index, day in enumerate(["2026-12-01", "2026-12-02", "2026-12-03"]):
            for game_index in range(8):
                correct = (game_index + day_index) % 2 == 0
                rows.append({
                    "game_id": f"{day_index}-{game_index}",
                    "date_result": day,
                    "tip_time_result": "13:00" if game_index % 2 == 0 else "20:00",
                    "projected_at_utc": (
                        f"{day}T17:00:00Z" if game_index % 2 == 0 else f"{day}T18:00:00Z"
                    ),
                    "projected_margin_home": 4.0 if correct else -4.0,
                    "actual_margin_home": 3.0 if correct else 2.0,
                })
        result = build_chronological_winner_confidence_bands(
            pd.DataFrame(rows), minimum_sample=10, bootstrap_iterations=250, seed=7
        )
        monthly = result[result["period_type"] == "monthly"]
        self.assertEqual(len(monthly), 1)
        row = monthly.iloc[0]
        self.assertEqual(int(row["games"]), 24)
        self.assertEqual(int(row["evaluation_dates"]), 3)
        self.assertEqual(row["date_block_ci_status"], "AVAILABLE")
        self.assertLessEqual(float(row["date_block_95_low_pct"]), float(row["winner_accuracy_pct"]))
        self.assertGreaterEqual(float(row["date_block_95_high_pct"]), float(row["winner_accuracy_pct"]))
        self.assertEqual(row["uncertainty_method"],
                         "DATE_BLOCK_BOOTSTRAP; Wilson interval retained as binomial reference")

    def test_chronological_winner_confidence_bands_flag_single_date_uncertainty(self):
        from app.backtest import build_chronological_winner_confidence_bands
        rows = pd.DataFrame([{
            "game_id": str(i), "date_result": "2026-12-01", "tip_time_result": "20:00",
            "projected_at_utc": "2026-12-01T18:00:00Z",
            "projected_margin_home": 4.0, "actual_margin_home": 3.0,
        } for i in range(12)])
        result = build_chronological_winner_confidence_bands(
            rows, minimum_sample=10, bootstrap_iterations=100
        )
        self.assertEqual(result.iloc[0]["date_block_ci_status"], "INSUFFICIENT_DATES")
        self.assertIsNone(result.iloc[0]["date_block_95_low_pct"])
        self.assertEqual(int(result.iloc[0]["evaluation_dates"]), 1)



    def test_identical_game_comparison_reports_date_block_intervals(self):
        from app.backtest import build_identical_game_v1_v2_market_comparison
        rows = []
        market = []
        for day_index, day in enumerate(["2026-12-01", "2026-12-02", "2026-12-03"]):
            for game_index in range(4):
                game_id = f"{day_index}-{game_index}"
                rows.append({
                    "game_id": game_id,
                    "date_result": None if game_index == 0 else day,
                    "date_pred": (
                        "12/02/2026" if day == "2026-12-02" and game_index == 0 else day
                    ),
                    "actual_margin_home": 5 if game_index % 2 == 0 else -4,
                    "projected_margin_home": 2,
                    "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": (
                        3 if game_index % 2 == 0 else -3
                    ),
                })
                market.append({"game_id": game_id, "favorite_won": int(game_index % 2 == 0)})
        result = build_identical_game_v1_v2_market_comparison(
            pd.DataFrame(rows), pd.DataFrame(market),
            minimum_sample=1, bootstrap_iterations=200, seed=17,
        )
        row = result.iloc[0]
        self.assertEqual(int(row["paired_games"]), 12)
        self.assertEqual(int(row["evaluation_dates"]), 3)
        self.assertEqual(row["date_block_ci_status"], "AVAILABLE")
        self.assertIsNotNone(row["v2_minus_v1_date_block_ci95_low_pp"])
        self.assertIsNotNone(row["v2_minus_market_date_block_ci95_high_pp"])
        self.assertEqual(row["uncertainty_method"],
                         "PAIRED_GAME_BOOTSTRAP_AND_PAIRED_TIP_DATE_BLOCK_BOOTSTRAP")

    def test_identical_game_comparison_flags_missing_date_metadata_for_cluster_ci(self):
        from app.backtest import build_identical_game_v1_v2_market_comparison
        rows = pd.DataFrame([{
            "game_id": f"g{i}", "actual_margin_home": 5 if i % 2 else -3,
            "projected_margin_home": 2,
            "v2model_v2_four_factor_matchup_prior_v1_espn_projected_margin_home": 3,
        } for i in range(1, 4)])
        market = pd.DataFrame([{"game_id": f"g{i}", "favorite_won": 1} for i in range(1, 4)])
        result = build_identical_game_v1_v2_market_comparison(
            rows, market, minimum_sample=1, bootstrap_iterations=100
        )
        self.assertEqual(result.iloc[0]["date_block_ci_status"], "MISSING_GAME_DATES")
        self.assertIsNone(result.iloc[0]["v2_minus_v1_date_block_ci95_low_pp"])



    def test_bet_selection_backtest_ranks_priced_lines_and_excludes_extreme_moneylines(self):
        from app.backtest import build_bet_selection_backtest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            rows = []
            def add(game_id, date, home, away, market, side, line, probability, odds, book="A"):
                rows.append({
                    "game_id": game_id, "date": date,
                    "home_team": home, "away_team": away, "book": book,
                    "period": "ft", "market": market,
                    "captured_at": date.replace("23:00:00Z", "22:30:00Z"),
                    "side": side, "line": line, "selection_line": line,
                    "odds": odds, "odds_format": "decimal",
                    "model_probability": probability, "model_version": "original_baseline_v1",
                    "selection": f"{side} {market}",
                })
            d1 = "2026-12-04T23:00:00Z"
            # G1: away +3.5 wins; home spread loses. The 1.01 moneyline is
            # a likely outcome only and must not outrank useful spread/total bets.
            add("g1", d1, "Alpha", "Beta", "spread", "home", -3.5, .18, 1.91)
            add("g1", d1, "Alpha", "Beta", "spread", "away", 3.5, .82, 1.95, "B")
            add("g1", d1, "Alpha", "Beta", "moneyline", "home", None, .99, 1.01)
            add("g1", d1, "Alpha", "Beta", "total", "under", 138.5, .75, 1.91)
            # G2: home -5.5 wins with the highest eligible probability.
            add("g2", d1, "Gamma", "Delta", "spread", "home", -5.5, .88, 1.90)
            add("g2", d1, "Gamma", "Delta", "spread", "away", 5.5, .12, 1.90)
            d2 = "2026-12-05T23:00:00Z"
            add("g3", d2, "Epsilon", "Zeta", "spread", "home", -2.5, .81, 1.91)
            pd.DataFrame(rows).to_csv(path, index=False)
            results = pd.DataFrame([
                {"game_id": "g1", "date_result": "12/04/2026",
                 "home_team_result": "Alpha", "away_team_result": "Beta",
                 "home_score": 68, "away_score": 70},
                {"game_id": "g2", "date_result": "12/04/2026",
                 "home_team_result": "Gamma", "away_team_result": "Delta",
                 "home_score": 80, "away_score": 65},
                {"game_id": "g3", "date_result": "12/05/2026",
                 "home_team_result": "Epsilon", "away_team_result": "Zeta",
                 "home_score": 70, "away_score": 65},
            ])
            summary, detail = build_bet_selection_backtest(
                path, results, top_n_values=(1, 5), probability_thresholds=(.80,),
                minimum_bets=1, minimum_dates=1,
            )
        all_market_summary = summary[
            summary["selection_scope"].eq("ALL_MARKETS")
            & summary["market_scope"].eq("ALL")
            & summary["price_scope"].eq("ALL")
        ]
        top_one = all_market_summary[all_market_summary["selection_rule"] == "top_n"].set_index("rule_value").loc[1]
        self.assertEqual(int(top_one["bets"]), 2)
        self.assertEqual(int(top_one["evaluation_dates"]), 2)
        self.assertEqual(int(top_one["wins"]), 2)
        self.assertEqual(int(top_one["losses"]), 0)
        self.assertEqual(top_one["date_block_ci_status"], "AVAILABLE")
        self.assertGreaterEqual(float(top_one["wilson_95_low_pct"]), 0.0)
        self.assertLessEqual(float(top_one["wilson_95_high_pct"]), 100.0)
        self.assertLessEqual(
            float(top_one["wilson_95_low_pct"]),
            float(top_one["win_rate_pct"]),
        )
        self.assertGreaterEqual(
            float(top_one["wilson_95_high_pct"]),
            float(top_one["win_rate_pct"]),
        )
        self.assertEqual(
            top_one["uncertainty_method"],
            "DATE_BLOCK_BOOTSTRAP; Wilson interval retained as binomial reference",
        )
        self.assertLessEqual(
            float(top_one["date_block_95_low_pct"]),
            float(top_one["win_rate_pct"]),
        )
        self.assertGreaterEqual(
            float(top_one["date_block_95_high_pct"]),
            float(top_one["win_rate_pct"]),
        )
        selected = detail[
            detail["selection_rule"].eq("top_n")
            & detail["selection_scope"].eq("ALL_MARKETS")
            & detail["market_scope"].eq("ALL")
            & detail["price_scope"].eq("ALL")
        ]
        self.assertFalse(((selected["market"] == "moneyline") &
                          (selected["best_decimal_odds"] < 1.10)).any())
        self.assertEqual(len(selected[selected["rule_value"] == 5]), 3)
        self.assertTrue(selected.groupby(["selection_rule", "rule_value", "date", "game_id"]).size().max() == 1)

    def test_bet_selection_backtest_retains_pushes_and_marks_small_samples(self):
        from app.backtest import build_bet_selection_backtest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            pd.DataFrame([{
                "game_id": "push", "date": "2026-12-04T23:00:00Z",
                "home_team": "Alpha", "away_team": "Beta", "book": "A",
                "period": "ft", "market": "total", "captured_at": "2026-12-04T22:30:00Z",
                "side": "over", "line": 140.0, "selection_line": 140.0,
                "odds": 1.91, "odds_format": "decimal", "model_probability": .72,
                "model_version": "original_baseline_v1", "selection": "over 140",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "push", "date_result": "12/04/2026",
                "home_team_result": "Alpha", "away_team_result": "Beta",
                "home_score": 70, "away_score": 70,
            }])
            summary, detail = build_bet_selection_backtest(
                path, results, top_n_values=(1,), probability_thresholds=(),
                minimum_bets=100, minimum_dates=10,
            )
        all_market = summary[
            summary["selection_scope"].eq("ALL_MARKETS")
            & summary["market_scope"].eq("ALL")
            & summary["price_scope"].eq("ALL")
        ].iloc[0]
        self.assertEqual(int(all_market["pushes"]), 1)
        self.assertEqual(int(all_market["bets"]), 1)
        self.assertEqual(all_market["status"], "INSUFFICIENT_SAMPLE")
        self.assertEqual(all_market["date_block_ci_status"], "SINGLE_DATE")
        self.assertTrue(pd.isna(all_market["date_block_95_low_pct"]))
        self.assertEqual(float(detail.iloc[0]["net_units"]), 0.0)

    def test_bet_selection_backtest_rejects_blank_game_ids_before_event_fallback(self):
        from app.backtest import build_bet_selection_backtest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            pd.DataFrame([{
                "game_id": "market-game", "date": "2026-12-04T23:00:00Z",
                "home_team": "Alpha", "away_team": "Beta", "book": "A",
                "period": "ft", "market": "moneyline", "captured_at": "2026-12-04T22:30:00Z",
                "side": "home", "line": None, "selection_line": None,
                "odds": 1.91, "odds_format": "decimal", "model_probability": .72,
                "model_version": "original_baseline_v1", "selection": "Alpha moneyline",
            }]).to_csv(path, index=False)
            # Blank result IDs must not be rescued by date/team fallback.
            results = pd.DataFrame([
                {"game_id": "", "date_result": "12/04/2026",
                 "home_team_result": "Alpha", "away_team_result": "Beta",
                 "home_score": 80, "away_score": 70},
                {"game_id": None, "date_result": "12/04/2026",
                 "home_team_result": "Gamma", "away_team_result": "Delta",
                 "home_score": 75, "away_score": 65},
            ])
            summary, detail = build_bet_selection_backtest(
                path, results, top_n_values=(1,), probability_thresholds=(),
            )
        self.assertTrue(summary.empty)
        self.assertTrue(detail.empty)


    def test_bet_selection_market_price_slices_separate_market_and_price_band(self):
        from app.backtest import build_bet_selection_market_price_slices
        detail = pd.DataFrame([
            {"model_version": "v1", "selection_rule": "top_n", "rule_value": 5,
             "date": "2026-12-04", "game_id": "g1", "market": "total", "side": "over",
             "best_decimal_odds": 1.91, "outcome": 1, "net_units": .91},
            {"model_version": "v1", "selection_rule": "top_n", "rule_value": 5,
             "date": "2026-12-05", "game_id": "g2", "market": "total", "side": "over",
             "best_decimal_odds": 2.10, "outcome": 0, "net_units": -1.0},
            {"model_version": "v1", "selection_rule": "top_n", "rule_value": 5,
             "date": "2026-12-05", "game_id": "g3", "market": "spread", "side": "home",
             "best_decimal_odds": 1.50, "outcome": None, "net_units": 0.0},
        ])
        result = build_bet_selection_market_price_slices(detail)
        total = result[(result["market"] == "total") & (result["price_band"] == "1.75-1.99")].iloc[0]
        self.assertEqual(int(total["bets"]), 1)
        self.assertEqual(int(total["wins"]), 1)
        self.assertEqual(float(total["win_rate_pct"]), 100.0)
        self.assertEqual(float(total["roi_pct"]), 91.0)
        spread = result[result["market"] == "spread"].iloc[0]
        self.assertEqual(int(spread["pushes"]), 1)
        self.assertTrue(pd.isna(spread["win_rate_pct"]))


    def test_selection_backtest_ranks_independently_within_market_and_price_pools(self):
        from app.backtest import build_bet_selection_backtest
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            rows = []
            def add(game_id, date, home, away, market, side, line, probability, odds, book="A"):
                rows.append({
                    "game_id": game_id, "date": date,
                    "home_team": home, "away_team": away, "book": book,
                    "period": "ft", "market": market,
                    "captured_at": date.replace("23:00:00Z", "22:30:00Z"),
                    "side": side, "line": line, "selection_line": line,
                    "odds": odds, "odds_format": "decimal",
                    "model_probability": probability, "model_version": "v1",
                    "selection": f"{side} {market}",
                })
            d1 = "2026-12-04T23:00:00Z"
            add("g1", d1, "Alpha", "Beta", "spread", "away", 3.5, .82, 1.95)
            add("g1", d1, "Alpha", "Beta", "spread", "home", -3.5, .18, 1.91)
            add("g1", d1, "Alpha", "Beta", "total", "under", 138.5, .75, 1.91)
            add("g2", d1, "Gamma", "Delta", "spread", "home", -5.5, .88, 1.90)
            add("g2", d1, "Gamma", "Delta", "spread", "away", 5.5, .12, 1.90)
            d2 = "2026-12-05T23:00:00Z"
            add("g3", d2, "Epsilon", "Zeta", "spread", "home", -2.5, .81, 1.91)
            pd.DataFrame(rows).to_csv(path, index=False)
            results = pd.DataFrame([
                {"game_id": "g1", "date_result": "12/04/2026",
                 "home_team_result": "Alpha", "away_team_result": "Beta",
                 "home_score": 68, "away_score": 70},
                {"game_id": "g2", "date_result": "12/04/2026",
                 "home_team_result": "Gamma", "away_team_result": "Delta",
                 "home_score": 80, "away_score": 65},
                {"game_id": "g3", "date_result": "12/05/2026",
                 "home_team_result": "Epsilon", "away_team_result": "Zeta",
                 "home_score": 70, "away_score": 65},
            ])
            summary, _ = build_bet_selection_backtest(
                path, results, top_n_values=(1,), probability_thresholds=(),
                minimum_bets=1, minimum_dates=1,
            )
        spread = summary[
            summary["selection_scope"].eq("MARKET")
            & summary["market_scope"].eq("spread")
            & summary["price_scope"].eq("ALL")
            & summary["selection_rule"].eq("top_n")
        ].iloc[0]
        spread_price = summary[
            summary["selection_scope"].eq("MARKET_PRICE_BAND")
            & summary["market_scope"].eq("spread")
            & summary["price_scope"].eq("1.75-1.99")
            & summary["selection_rule"].eq("top_n")
        ].iloc[0]
        total = summary[
            summary["selection_scope"].eq("MARKET")
            & summary["market_scope"].eq("total")
            & summary["selection_rule"].eq("top_n")
        ].iloc[0]
        self.assertEqual(int(spread["bets"]), 2)
        self.assertEqual(int(spread["wins"]), 2)
        self.assertEqual(int(spread_price["bets"]), 2)
        self.assertEqual(int(spread_price["wins"]), 2)
        self.assertEqual(int(total["bets"]), 1)
        self.assertEqual(int(total["wins"]), 1)

    def test_chronological_selection_validation_uses_only_prior_dates_to_choose_rule(self):
        from app.backtest import build_chronological_selection_validation
        rows = []
        dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"]
        top_n_outcomes = [[1, 1], [1, 0], [0], [1]]
        threshold_outcomes = [[1, 0], [0, 0], [1], [0]]
        for rule, values in (("top_n", top_n_outcomes), ("minimum_probability", threshold_outcomes)):
            rule_value = 2 if rule == "top_n" else .80
            for day, outcomes in zip(dates, values):
                for index, outcome in enumerate(outcomes):
                    rows.append({
                        "model_version": "v1", "selection_scope": "MARKET",
                        "market_scope": "spread", "price_scope": "ALL",
                        "selection_rule": rule, "rule_value": rule_value,
                        "date": day, "game_id": f"{rule}-{day}-{index}",
                        "outcome": outcome, "net_units": .9 if outcome else -1.0,
                    })
        summary, detail = build_chronological_selection_validation(
            pd.DataFrame(rows), minimum_training_dates=2, minimum_training_bets=4,
            minimum_holdout_bets=1, minimum_holdout_dates=2, bootstrap_iterations=200,
        )
        first_test = detail[detail["test_date"].eq("2026-12-03")].iloc[0]
        self.assertEqual(first_test["selected_rule"], "top_n")
        self.assertEqual(float(first_test["training_win_rate_pct"]), 75.0)
        self.assertEqual(int(first_test["holdout_wins"]), 0)
        self.assertEqual(int(first_test["holdout_losses"]), 1)
        result = summary.iloc[0]
        self.assertEqual(int(result["holdout_dates"]), 2)
        self.assertEqual(int(result["holdout_bets"]), 2)
        self.assertEqual(int(result["holdout_wins"]), 1)
        self.assertEqual(int(result["holdout_losses"]), 1)
        self.assertEqual(result["date_block_ci_status"], "AVAILABLE")
        self.assertEqual(result["status"], "WALK_FORWARD_EVALUATION_ONLY")

    def test_chronological_selection_validation_flags_insufficient_history_dates(self):
        from app.backtest import build_chronological_selection_validation
        detail = pd.DataFrame([{
            "model_version": "v1", "selection_scope": "ALL_MARKETS",
            "market_scope": "ALL", "price_scope": "ALL",
            "selection_rule": "top_n", "rule_value": 5,
            "date": "2026-12-01", "game_id": "g1",
            "outcome": 1, "net_units": .9,
        }])
        summary, walk_detail = build_chronological_selection_validation(detail)
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary.iloc[0]["status"], "INSUFFICIENT_HISTORY_DATES")
        self.assertTrue(walk_detail.empty)


    def test_market_result_match_audit_counts_id_fallback_ambiguous_and_unmatched(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "model_market_history.csv"
            quotes = []
            events = [
                ("q1", "Alpha", "Beta"),
                ("q2", "Gamma", "Delta"),
                ("q3", "Epsilon", "Zeta"),
                ("q4", "Unknown", "Opponent"),
            ]
            for game_id, home, away in events:
                quotes.append({
                    "game_id": game_id, "date": "2026-12-05T20:00:00Z",
                    "home_team": home, "away_team": away, "period": "ft",
                    "market": "spread", "captured_at": "2026-12-05T19:30:00Z",
                    "model_version": "v1",
                })
            quotes.append({
                "game_id": "q5", "date": "2026-12-05T20:00:00Z",
                "home_team": "Invalid", "away_team": "Snapshot",
                "period": "ft", "market": "spread",
                "captured_at": "2026-12-05T19:45:00Z",
                "historical_snapshot_at": "2026-12-05T19:30:00Z",
            })
            pd.DataFrame(quotes).to_csv(path, index=False)
            results = pd.DataFrame([
                {"game_id": "q1", "date_result": "12/05/2026",
                 "home_team_result": "Alpha", "away_team_result": "Beta",
                 "home_score": 70, "away_score": 65},
                {"game_id": "", "date_result": "12/05/2026",
                 "home_team_result": "Gamma", "away_team_result": "Delta",
                 "home_score": 70, "away_score": 65},
                {"game_id": "r3a", "date_result": "12/05/2026",
                 "home_team_result": "Epsilon", "away_team_result": "Zeta",
                 "home_score": 70, "away_score": 65},
                {"game_id": "r3b", "date_result": "12/05/2026",
                 "home_team_result": "Epsilon", "away_team_result": "Zeta",
                 "home_score": 70, "away_score": 65},
            ])
            audit = build_market_result_match_audit(path, results)
        row = audit.iloc[0]
        self.assertEqual(int(row["quote_games"]), 4)
        self.assertEqual(int(row["matched_by_game_id"]), 1)
        self.assertEqual(int(row["matched_by_event_fallback"]), 1)
        self.assertEqual(int(row["settled_results_missing_game_id"]), 1)
        self.assertEqual(int(row["ambiguous_event_fallback"]), 1)
        self.assertEqual(int(row["unmatched_quote_games"]), 1)
        self.assertEqual(int(row["invalid_historical_timestamp_rows"]), 1)
        self.assertEqual(row["status"], "MATCH_REVIEW_REQUIRED")


    def test_market_result_match_audit_separates_pending_and_live_fixtures(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "q-final", "date": "2026-12-08T20:00:00Z",
                 "home_team": "Alpha", "away_team": "Beta", "period": "ft",
                 "market": "spread", "captured_at": "2026-12-08T19:30:00Z"},
                {"game_id": "q-pre", "date": "2026-12-08T21:00:00Z",
                 "home_team": "Gamma", "away_team": "Delta", "period": "ft",
                 "market": "spread", "captured_at": "2026-12-08T20:30:00Z"},
                {"game_id": "q-live", "date": "2026-12-08T22:00:00Z",
                 "home_team": "Epsilon", "away_team": "Zeta", "period": "ft",
                 "market": "spread", "captured_at": "2026-12-08T21:30:00Z"},
                {"game_id": "q-unknown", "date": "2026-12-08T23:00:00Z",
                 "home_team": "Unknown", "away_team": "Opponent", "period": "ft",
                 "market": "spread", "captured_at": "2026-12-08T22:30:00Z"},
            ]).to_csv(path, index=False)
            schedule = pd.DataFrame([
                {"game_id": "s-final", "date": "12/08/2026",
                 "home_team": "Alpha", "away_team": "Beta",
                 "home_score": 70, "away_score": 65, "status": "final"},
                {"game_id": "s-pre", "date": "12/08/2026",
                 "home_team": "Gamma", "away_team": "Delta",
                 "home_score": None, "away_score": None, "status": "pre"},
                {"game_id": "s-live", "date": "12/08/2026",
                 "home_team": "Epsilon", "away_team": "Zeta",
                 "home_score": 30, "away_score": 28, "status": "live"},
            ])
            audit = build_market_result_match_audit(path, schedule)
        row = audit.iloc[0]
        self.assertEqual(int(row["quote_games"]), 4)
        self.assertEqual(int(row["matched_by_event_fallback"]), 1)
        self.assertEqual(int(row["pending_quote_games"]), 2)
        self.assertEqual(int(row["unmatched_quote_games"]), 1)
        self.assertEqual(int(row["settled_games"]), 1)
        self.assertEqual(int(row["settled_games_with_quote"]), 1)
        self.assertEqual(int(row["settled_games_without_quote"]), 0)
        self.assertEqual(row["status"], "MATCH_REVIEW_REQUIRED")


    def test_torvik_archive_results_convert_margin_and_total_to_scores(self):
        from app.backtest import build_torvik_archive_settled_results
        archive = pd.DataFrame([
            {
                "game_id": "g1", "date": "12/05/2026",
                "home_team": "Alpha", "away_team": "Beta",
                "actual_margin_home": 10, "actual_total": 150,
            },
            {
                "game_id": "g2", "date": "12/05/2026",
                "home_team": "Gamma", "away_team": "Delta",
                "actual_margin_home": None, "actual_total": 140,
            },
        ])
        results = build_torvik_archive_settled_results(archive)
        self.assertEqual(len(results), 1)
        self.assertEqual(results.iloc[0]["game_id"], "g1")
        self.assertEqual(float(results.iloc[0]["home_score"]), 80.0)
        self.assertEqual(float(results.iloc[0]["away_score"]), 70.0)


    def test_market_result_match_audit_reports_invalid_only_historical_cohort(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([{
                "game_id": "q1", "date": "2026-12-05T20:00:00Z",
                "home_team": "Alpha", "away_team": "Beta",
                "period": "ft", "market": "moneyline",
                "captured_at": "2026-12-05T19:45:00Z",
                "historical_snapshot_at": "2026-12-05T19:30:00Z",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "q1", "date_result": "12/05/2026",
                "home_team_result": "Alpha", "away_team_result": "Beta",
                "home_score": 70, "away_score": 65,
            }])
            audit = build_market_result_match_audit(path, results)
        self.assertEqual(len(audit), 1)
        row = audit.iloc[0]
        self.assertEqual(int(row["quote_games"]), 0)
        self.assertEqual(int(row["invalid_historical_timestamp_rows"]), 1)
        self.assertEqual(int(row["settled_games_without_quote"]), 1)
        self.assertEqual(row["status"], "MATCH_REVIEW_REQUIRED")


    def test_market_result_match_audit_falls_back_when_quote_game_id_is_missing(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([{
                "game_id": "", "date": "2026-12-05T20:00:00Z",
                "home_team": "Alpha", "away_team": "Beta",
                "period": "ft", "market": "spread",
                "captured_at": "2026-12-05T19:30:00Z",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "settled-1", "date_result": "12/05/2026",
                "home_team_result": "Alpha", "away_team_result": "Beta",
                "home_score": 70, "away_score": 65,
            }])
            audit = build_market_result_match_audit(path, results)
        row = audit.iloc[0]
        self.assertEqual(int(row["matched_by_game_id"]), 0)
        self.assertEqual(int(row["matched_by_event_fallback"]), 1)
        self.assertEqual(int(row["settled_games_with_quote"]), 1)
        self.assertEqual(int(row["settled_games_without_quote"]), 0)

    def test_market_result_match_audit_rejects_stable_id_with_wrong_teams(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([{
                "game_id": "same-id", "date": "2026-12-05T20:00:00Z",
                "home_team": "Alpha", "away_team": "Beta",
                "period": "ft", "market": "spread",
                "captured_at": "2026-12-05T19:30:00Z",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "same-id", "date_result": "12/05/2026",
                "home_team_result": "Gamma", "away_team_result": "Delta",
                "home_score": 70, "away_score": 65,
            }])
            audit = build_market_result_match_audit(path, results)
        row = audit.iloc[0]
        self.assertEqual(int(row["matched_by_game_id"]), 0)
        self.assertEqual(int(row["game_id_team_mismatch"]), 1)
        self.assertEqual(int(row["settled_games_with_quote"]), 0)
        self.assertEqual(int(row["settled_games_without_quote"]), 1)
        self.assertEqual(row["status"], "MATCH_REVIEW_REQUIRED")


    def test_market_result_match_audit_stable_id_survives_adjacent_date_mismatch(self):
        from app.backtest import build_market_result_match_audit
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            pd.DataFrame([{
                "game_id": "stable-1", "date": "2026-12-06T20:00:00Z",
                "home_team": "Alpha", "away_team": "Beta",
                "period": "ft", "market": "moneyline",
                "captured_at": "2026-12-06T19:30:00Z",
            }]).to_csv(path, index=False)
            results = pd.DataFrame([{
                "game_id": "stable-1", "date_result": "12/05/2026",
                "home_team_result": "Alpha", "away_team_result": "Beta",
                "home_score": 70, "away_score": 65,
            }])
            audit = build_market_result_match_audit(path, results)
        self.assertEqual(len(audit), 1)
        row = audit.iloc[0]
        self.assertEqual(int(row["matched_by_game_id"]), 1)
        self.assertEqual(int(row["settled_games_with_quote"]), 1)
        self.assertEqual(int(row["settled_games_without_quote"]), 0)
        self.assertEqual(row["status"], "AUDIT_AVAILABLE")



if __name__ == "__main__":
    unittest.main()


class HybridMarginTotalBacktestTests(unittest.TestCase):
    def test_hybrid_components_use_identical_games_and_keep_margin_total_independent(self):
        from app.backtest import build_hybrid_margin_total_backtest

        rows = pd.DataFrame([
            {
                "game_id": f"g{i}",
                "date_result": f"2026-12-0{(i % 3) + 1}",
                "actual_margin_home": 6.0,
                "actual_total": 150.0,
                "projected_margin_home": 4.0,
                "projected_total": 148.0,
                "v2model_four_factor_projected_margin_home": 8.0,
                "v2model_four_factor_projected_total": 153.0,
                "v2model_four_factor_model": "four_factor_test",
            }
            for i in range(1, 7)
        ])
        result = build_hybrid_margin_total_backtest(
            rows, minimum_sample=10, bootstrap_iterations=100, seed=7
        )
        self.assertEqual(len(result), 4)
        self.assertTrue(result["paired_games"].eq(6).all())
        self.assertTrue(result["evaluation_dates"].eq(3).all())
        by_variant = result.set_index("variant")
        self.assertEqual(by_variant.loc["V1", "margin_mae"], 2.0)
        self.assertEqual(by_variant.loc["V1", "total_mae"], 2.0)
        self.assertEqual(by_variant.loc["V2", "margin_mae"], 2.0)
        self.assertEqual(by_variant.loc["V2", "total_mae"], 3.0)
        self.assertEqual(by_variant.loc["HYBRID_V2_MARGIN_V1_TOTAL", "margin_mae"], 2.0)
        self.assertEqual(by_variant.loc["HYBRID_V2_MARGIN_V1_TOTAL", "total_mae"], 2.0)
        self.assertEqual(by_variant.loc["HYBRID_V1_MARGIN_V2_TOTAL", "margin_mae"], 2.0)
        self.assertEqual(by_variant.loc["HYBRID_V1_MARGIN_V2_TOTAL", "total_mae"], 3.0)
        self.assertTrue(result["status"].eq("INSUFFICIENT_SAMPLE").all())
        self.assertTrue(result["date_block_ci_status"].eq("AVAILABLE").all())

    def test_hybrid_excludes_unpaired_missing_v2_and_deduplicates_game_id(self):
        from app.backtest import build_hybrid_margin_total_backtest

        rows = pd.DataFrame([
            {"game_id": "same", "actual_margin_home": 5, "actual_total": 145,
             "projected_margin_home": 4, "projected_total": 144,
             "v2_projected_margin_home": 6, "v2_projected_total": 146},
            {"game_id": "same", "actual_margin_home": 5, "actual_total": 145,
             "projected_margin_home": 4, "projected_total": 144,
             "v2_projected_margin_home": 6, "v2_projected_total": 146},
            {"game_id": "missing-v2", "actual_margin_home": 5, "actual_total": 145,
             "projected_margin_home": 4, "projected_total": 144,
             "v2_projected_margin_home": None, "v2_projected_total": None},
        ])
        result = build_hybrid_margin_total_backtest(
            rows, minimum_sample=1, bootstrap_iterations=50
        )
        self.assertEqual(len(result), 4)
        self.assertTrue(result["paired_games"].eq(1).all())
        self.assertTrue(result["date_block_ci_status"].eq("MISSING_DATES").all())

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.market_history_coverage import (
    build_market_history_coverage,
    build_pregame_market_snapshot_depth,
)


class MarketHistoryCoverageTests(unittest.TestCase):
    def test_reports_pregame_coverage_and_paired_moneyline_quote_skew(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T19:00:00Z", "period": "ft", "market": "moneyline", "book": "A", "side": "home"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T19:05:00Z", "period": "ft", "market": "moneyline", "book": "A", "side": "away"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T20:01:00Z", "period": "ft", "market": "moneyline", "book": "A", "side": "home"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "", "period": "ft", "market": "moneyline", "book": "A", "side": "home"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T19:10:00Z", "period": "ft", "market": "moneyline", "book": "", "side": "home"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T19:12:00Z", "period": "ft", "market": "moneyline", "book": "", "side": "away"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "2026-12-08T19:00:00Z", "period": "ft", "market": "spread", "book": "A", "side": "home"},
            ]).to_csv(path, index=False)
            result = build_market_history_coverage(path)

        ml = result[result["market"] == "moneyline"].iloc[0]
        spread = result[result["market"] == "spread"].iloc[0]
        self.assertEqual(int(ml["unique_games"]), 1)
        self.assertEqual(int(ml["pregame_rows"]), 4)
        self.assertEqual(int(ml["post_tip_rows"]), 1)
        self.assertEqual(int(ml["missing_timestamp_rows"]), 1)
        self.assertEqual(int(ml["games_with_pregame_snapshot"]), 1)
        self.assertEqual(int(ml["paired_moneyline_games"]), 1)
        self.assertEqual(int(ml["paired_moneyline_books"]), 1)
        self.assertEqual(float(ml["median_home_away_capture_skew_minutes"]), 5.0)
        self.assertEqual(int(spread["games_with_pregame_snapshot"]), 1)

    def test_missing_or_invalid_history_returns_stable_empty_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            result = build_market_history_coverage(Path(directory) / "missing.csv")
        self.assertTrue(result.empty)
        self.assertIn("pregame_game_coverage_pct", result.columns)



    def test_uses_engine_observation_when_provider_capture_is_missing_and_labels_it(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z", "captured_at": "",
                 "observed_at": "2026-12-08T19:00:00Z", "period": "ft", "market": "spread",
                 "book": "A", "side": "home"},
                {"game_id": "g2", "date": "2026-12-08T20:00:00Z", "captured_at": "",
                 "observed_at": "2026-12-08T20:01:00Z", "period": "ft", "market": "spread",
                 "book": "A", "side": "home"},
            ]).to_csv(path, index=False)
            result = build_market_history_coverage(path)

        row = result.iloc[0]
        self.assertEqual(int(row["provider_timestamp_rows"]), 0)
        self.assertEqual(int(row["engine_observation_timestamp_rows"]), 2)
        self.assertEqual(int(row["pregame_rows"]), 1)
        self.assertEqual(int(row["post_tip_rows"]), 1)
        self.assertEqual(row["status"], "ENGINE_OBSERVATION_ONLY")

    def test_provider_capture_timestamp_takes_precedence_over_engine_observation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odds_history.csv"
            pd.DataFrame([{
                "game_id": "g1", "date": "2026-12-08T20:00:00Z",
                "captured_at": "2026-12-08T20:01:00Z",
                "observed_at": "2026-12-08T19:00:00Z",
                "period": "ft", "market": "spread", "book": "A", "side": "home",
            }]).to_csv(path, index=False)
            result = build_market_history_coverage(path)

        row = result.iloc[0]
        self.assertEqual(int(row["provider_timestamp_rows"]), 1)
        self.assertEqual(int(row["engine_observation_timestamp_rows"]), 0)
        self.assertEqual(int(row["pregame_rows"]), 0)
        self.assertEqual(int(row["post_tip_rows"]), 1)



    def test_schedule_coverage_uses_unordered_team_pair_and_reports_missing_events(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "odds_history.csv"
            schedule_path = Path(directory) / "schedule_history.csv"
            pd.DataFrame([{
                "game_id": "provider-1", "date": "2026-12-08T20:00:00Z",
                "captured_at": "2026-12-08T19:00:00Z", "observed_at": "",
                "period": "ft", "market": "moneyline", "book": "A", "side": "home",
                "home_team": "Arizona St.", "away_team": "Oklahoma",
            }]).to_csv(history_path, index=False)
            pd.DataFrame([
                {"game_id": "ncaa-1", "date": "12/08/2026", "home_team": "Oklahoma", "away_team": "Arizona State"},
                {"game_id": "ncaa-2", "date": "12/08/2026", "home_team": "Duke", "away_team": "North Carolina"},
            ]).to_csv(schedule_path, index=False)
            result = build_market_history_coverage(history_path, schedule_path)

        row = result.iloc[0]
        self.assertEqual(int(row["schedule_games_in_period"]), 2)
        self.assertEqual(int(row["schedule_games_with_pregame_snapshot"]), 1)
        self.assertEqual(float(row["schedule_market_coverage_pct"]), 50.0)
        self.assertEqual(int(row["scheduled_games_without_pregame_snapshot"]), 1)
        self.assertEqual(int(row["market_games_not_in_schedule"]), 0)



    def test_schedule_coverage_counts_dates_missing_for_one_market(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "odds_history.csv"
            schedule_path = Path(directory) / "schedule_history.csv"
            pd.DataFrame([
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T19:00:00Z", "period": "ft",
                 "market": "moneyline", "book": "A", "side": "home",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g2", "date": "2026-12-09T20:00:00Z",
                 "captured_at": "2026-12-09T19:00:00Z", "period": "ft",
                 "market": "spread", "book": "A", "side": "home",
                 "home_team": "Kansas", "away_team": "Baylor"},
            ]).to_csv(history_path, index=False)
            pd.DataFrame([
                {"game_id": "s1", "date": "12/08/2026",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "s2", "date": "12/09/2026",
                 "home_team": "Kansas", "away_team": "Baylor"},
            ]).to_csv(schedule_path, index=False)
            result = build_market_history_coverage(history_path, schedule_path)

        moneyline = result[result["market"] == "moneyline"].iloc[0]
        self.assertEqual(int(moneyline["schedule_games_in_period"]), 1)
        self.assertEqual(int(moneyline["schedule_games_with_pregame_snapshot"]), 1)
        self.assertEqual(int(moneyline["scheduled_games_without_pregame_snapshot"]), 0)
        self.assertEqual(float(moneyline["schedule_market_coverage_pct"]), 100.0)
        self.assertEqual(int(moneyline["archive_window_schedule_games"]), 2)
        self.assertEqual(int(moneyline["archive_window_schedule_games_with_pregame_snapshot"]), 1)
        self.assertEqual(int(moneyline["archive_window_scheduled_games_without_pregame_snapshot"]), 1)
        self.assertEqual(float(moneyline["archive_window_schedule_market_coverage_pct"]), 50.0)



    def test_missing_schedule_events_use_archive_wide_window_and_strict_pregame_quotes(self):
        from app.market_history_coverage import build_missing_market_schedule_events
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "odds_history.csv"
            schedule_path = Path(directory) / "schedule_history.csv"
            pd.DataFrame([
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T19:00:00Z", "period": "ft",
                 "market": "moneyline", "book": "A", "side": "home",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T19:00:00Z", "period": "ft",
                 "market": "moneyline", "book": "A", "side": "away",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g2", "date": "2026-12-09T20:00:00Z",
                 "captured_at": "2026-12-09T19:00:00Z", "period": "ft",
                 "market": "spread", "home_team": "Kansas", "away_team": "Baylor"},
                {"game_id": "g3", "date": "2026-12-09T20:00:00Z",
                 "captured_at": "2026-12-09T20:00:00Z", "period": "ft",
                 "market": "moneyline", "home_team": "Iowa", "away_team": "Drake"},
            ]).to_csv(history_path, index=False)
            pd.DataFrame([
                {"game_id": "s1", "date": "12/08/2026",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "s2", "date": "12/09/2026",
                 "home_team": "Kansas", "away_team": "Baylor"},
                {"game_id": "s3", "date": "12/09/2026",
                 "home_team": "Iowa", "away_team": "Drake"},
            ]).to_csv(schedule_path, index=False)
            result = build_missing_market_schedule_events(
                history_path, schedule_path, period="ft", market="moneyline"
            )
        self.assertEqual(len(result), 2)
        self.assertEqual(set(result["schedule_game_id"]), {"s2", "s3"})
        self.assertTrue(result["coverage_status"].eq("MISSING_PAIRED_SAME_BOOK_PREGAME_QUOTE").all())




class MarketSnapshotDepthAuditTests(unittest.TestCase):
    def test_per_game_depth_counts_only_strict_pregame_quotes_and_provenance(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odds_history.csv"
            pd.DataFrame([
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T19:00:00Z", "observed_at": "",
                 "period": "ft", "market": "moneyline", "book": "A", "side": "home",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T19:05:00Z", "observed_at": "",
                 "period": "ft", "market": "moneyline", "book": "A", "side": "away",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "2026-12-08T20:01:00Z", "observed_at": "",
                 "period": "ft", "market": "moneyline", "book": "B", "side": "home",
                 "home_team": "Duke", "away_team": "North Carolina"},
                {"game_id": "g1", "date": "2026-12-08T20:00:00Z",
                 "captured_at": "", "observed_at": "2026-12-08T19:10:00Z",
                 "period": "ft", "market": "moneyline", "book": "B", "side": "away",
                 "home_team": "Duke", "away_team": "North Carolina"},
            ]).to_csv(path, index=False)
            result = build_pregame_market_snapshot_depth(path)

        self.assertEqual(len(result), 1)
        row = result.iloc[0]
        self.assertEqual(int(row["quote_rows"]), 4)
        self.assertEqual(int(row["pregame_quote_rows"]), 3)
        self.assertEqual(int(row["post_tip_quote_rows"]), 1)
        self.assertEqual(int(row["provider_timestamp_rows"]), 3)
        self.assertEqual(int(row["engine_observation_timestamp_rows"]), 1)
        self.assertEqual(int(row["distinct_pregame_capture_timestamps"]), 3)
        self.assertEqual(int(row["distinct_pregame_books"]), 2)
        self.assertEqual(int(row["paired_moneyline_books"]), 1)
        self.assertEqual(row["pregame_sides_seen"], "away|home")


    def test_historical_snapshot_time_is_used_for_pregame_coverage_and_capture_depth(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "odds_history.csv"
            pd.DataFrame([
                {
                    "game_id": "g1", "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T18:00:00Z",
                    "historical_snapshot_at": "2026-12-08T19:45:00Z",
                    "period": "ft", "market": "moneyline", "book": "A", "side": "home",
                    "home_team": "Duke", "away_team": "North Carolina",
                },
                {
                    "game_id": "g1", "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T18:00:00Z",
                    "historical_snapshot_at": "2026-12-08T19:50:00Z",
                    "period": "ft", "market": "moneyline", "book": "A", "side": "away",
                    "home_team": "Duke", "away_team": "North Carolina",
                },
            ]).to_csv(path, index=False)
            coverage = build_market_history_coverage(path)
            depth = build_pregame_market_snapshot_depth(path)

        row = coverage.iloc[0]
        self.assertEqual(int(row["provider_timestamp_rows"]), 2)
        self.assertEqual(int(row["historical_snapshot_timestamp_rows"]), 2)
        self.assertEqual(int(row["engine_observation_timestamp_rows"]), 0)
        self.assertEqual(int(row["pregame_rows"]), 2)
        self.assertEqual(int(row["distinct_capture_runs"]), 2)
        self.assertEqual(float(row["median_minutes_before_tip"]), 12.5)
        self.assertEqual(row["status"], "HISTORICAL_SNAPSHOT_TIMESTAMP_COVERAGE")
        depth_row = depth.iloc[0]
        self.assertEqual(int(depth_row["distinct_pregame_capture_timestamps"]), 2)
        self.assertEqual(int(depth_row["historical_snapshot_timestamp_rows"]), 2)
        self.assertEqual(float(depth_row["first_capture_minutes_before_tip"]), 15.0)
        self.assertEqual(float(depth_row["last_capture_minutes_before_tip"]), 10.0)

    def test_historical_snapshot_at_tip_is_not_rescued_by_older_provider_update(self):
        from app.market_history_coverage import build_missing_market_schedule_events
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "odds_history.csv"
            schedule_path = Path(directory) / "schedule_history.csv"
            pd.DataFrame([
                {
                    "game_id": "provider-g1", "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T19:00:00Z",
                    "historical_snapshot_at": "2026-12-08T20:00:00Z",
                    "period": "ft", "market": "moneyline", "book": "A", "side": "home",
                    "home_team": "Duke", "away_team": "North Carolina",
                },
                {
                    "game_id": "provider-g1", "date": "2026-12-08T20:00:00Z",
                    "captured_at": "2026-12-08T19:00:00Z",
                    "historical_snapshot_at": "2026-12-08T20:00:00Z",
                    "period": "ft", "market": "moneyline", "book": "A", "side": "away",
                    "home_team": "Duke", "away_team": "North Carolina",
                },
            ]).to_csv(history_path, index=False)
            pd.DataFrame([{
                "game_id": "ncaa-g1", "date": "12/08/2026",
                "home_team": "Duke", "away_team": "North Carolina",
            }]).to_csv(schedule_path, index=False)
            result = build_missing_market_schedule_events(
                history_path, schedule_path, period="ft", market="moneyline"
            )
        self.assertEqual(len(result), 1)
        self.assertEqual(result.iloc[0]["schedule_game_id"], "ncaa-g1")
        self.assertEqual(
            result.iloc[0]["coverage_status"],
            "MISSING_PAIRED_SAME_BOOK_PREGAME_QUOTE",
        )


if __name__ == "__main__":
    unittest.main()

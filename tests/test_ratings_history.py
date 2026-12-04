import tempfile
import unittest
from pathlib import Path

import pandas as pd

from app.ratings_history import (append_ratings_snapshot, select_ratings_snapshot_asof, evaluate_ratings_history_backtest, _game_tip_utc)


class RatingsHistoryTests(unittest.TestCase):
    def test_snapshots_are_append_only_idempotent_and_asof_safe(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings_history.csv"
            first = pd.DataFrame([{"team": "Team A", "adjoe": 110, "adjde": 95, "adjt": 68}])
            later = pd.DataFrame([{"team": "Team A", "adjoe": 112, "adjde": 94, "adjt": 69}])
            append_ratings_snapshot(path, 2027, "2026-12-01T12:00:00Z", first)
            append_ratings_snapshot(path, 2027, "2026-12-01T12:00:00Z", first)
            history = append_ratings_snapshot(path, 2027, "2026-12-02T12:00:00Z", later)

            self.assertEqual(len(history), 2)
            before = select_ratings_snapshot_asof(
                history, "team a", 2027, "2026-12-02T12:00:00Z"
            )
            at_latest = select_ratings_snapshot_asof(
                history, "Team A", 2027, "2026-12-02T12:00:00.001Z"
            )
            self.assertEqual(before["adjoe"], 110)
            self.assertEqual(at_latest["adjoe"], 112)

    def test_future_and_wrong_season_snapshots_are_never_selected(self):
        history = pd.DataFrame([
            {"team": "Team A", "season": 2027, "observed_at_utc": "2026-12-04T22:00:00Z", "adjoe": 115},
            {"team": "Team A", "season": 2026, "observed_at_utc": "2026-12-04T13:00:00Z", "adjoe": 105},
        ])
        self.assertIsNone(select_ratings_snapshot_asof(
            history, "Team A", 2027, "2026-12-04T22:00:00Z"
        ))

    def test_invalid_timestamp_and_alias_collision_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ratings_history.csv"
            frame = pd.DataFrame([
                {"team": "Team A", "adjoe": 110},
                {"team": "team a", "adjoe": 111},
            ])
            with self.assertRaises(ValueError):
                append_ratings_snapshot(path, 2027, "not-a-time", frame.iloc[:1])
            with self.assertRaises(ValueError):
                append_ratings_snapshot(path, 2027, "2026-12-04T12:00:00Z", frame)


    def test_asof_replay_uses_only_snapshots_strictly_before_tip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            history_path = root / "ratings_history.csv"
            factor_history_path = root / "team_factors_history.csv"
            pd.DataFrame([
                {"game_id": "eligible", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "home_team": "Team A", "away_team": "Team B", "status": "final",
                 "home_score": 80, "away_score": 70, "neutral_site": False},
                {"game_id": "missing", "date": "12/04/2026", "tip_time": "6:00 PM ET",
                 "home_team": "Team A", "away_team": "Team C", "status": "final",
                 "home_score": 75, "away_score": 72, "neutral_site": True},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"team": "Team A", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "adjoe": 110, "adjde": 95, "adjt": 68, "rank": 1},
                {"team": "Team B", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "adjoe": 100, "adjde": 105, "adjt": 66, "rank": 2},
                # Exact tip is not pregame and must never be selected.
                {"team": "Team B", "season": 2027, "observed_at_utc": "2026-12-04T23:00:00Z",
                 "adjoe": 130, "adjde": 80, "adjt": 75, "rank": 3},
            ]).to_csv(history_path, index=False)

            pd.DataFrame([
                {"team": "Team A", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "efg_pct": 52, "efg_pct_def": 50, "to_pct": 17, "to_pct_def": 18,
                 "or_pct": 30, "dr_pct": 70, "ftr": 0.30, "ftr_def": 0.30,
                 "games_played": 10, "source": "ESPN"},
                {"team": "Team B", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "efg_pct": 51, "efg_pct_def": 51, "to_pct": 18, "to_pct_def": 17,
                 "or_pct": 29, "dr_pct": 71, "ftr": 0.29, "ftr_def": 0.31,
                 "games_played": 10, "source": "ESPN"},
                # At-tip factor data is not eligible.
                {"team": "Team B", "season": 2027, "observed_at_utc": "2026-12-04T23:00:00Z",
                 "efg_pct": 65, "efg_pct_def": 40, "to_pct": 10, "to_pct_def": 10,
                 "or_pct": 40, "dr_pct": 80, "ftr": 0.40, "ftr_def": 0.40,
                 "games_played": 11, "source": "ESPN"},
            ]).to_csv(factor_history_path, index=False)

            rows, summary = evaluate_ratings_history_backtest(
                schedule, history_path, factor_history_path
            )
            self.assertEqual(list(rows["game_id"]), ["eligible"])
            self.assertEqual(summary["games"], 1)
            self.assertEqual(summary["missing_snapshots"], 1)
            self.assertTrue(summary["strict_pre_tip_only"])
            self.assertEqual(rows.iloc[0]["away_snapshot_at_utc"], "2026-12-04T15:00:00Z")
            self.assertEqual(rows.iloc[0]["v2_four_factor_status"], "APPLIED")
            self.assertEqual(rows.iloc[0]["away_factor_snapshot_at_utc"], "2026-12-04T15:00:00Z")
            self.assertEqual(summary["v2_four_factor_games"], 1)
            self.assertIsNotNone(summary["v2_margin_mae"])
            self.assertIsNotNone(summary["v2_margin_mae_delta_vs_v1"])
            self.assertIsNotNone(summary["v2_total_mae_delta_vs_v1"])
            self.assertEqual(summary["v2_margin_better_games"], int(
                rows.iloc[0]["v2_margin_abs_error"] < rows.iloc[0]["margin_abs_error"]
            ))
            self.assertEqual(
                summary["v2_four_factor_v1_margin_mae"],
                summary["margin_mae"],
            )
            self.assertAlmostEqual(
                summary["v2_four_factor_margin_mae_delta_vs_v1"],
                round(summary["v2_four_factor_margin_mae"] - summary["v2_four_factor_v1_margin_mae"], 3),
            )


    def test_tip_parser_converts_eastern_clock_to_utc(self):
        parsed = _game_tip_utc("12/04/2026", "6:00 PM ET")
        self.assertEqual(parsed.isoformat(), "2026-12-04T23:00:00+00:00")

    def test_replay_separates_pre_archive_games_from_missing_team_snapshots(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            schedule = root / "schedule.csv"
            history_path = root / "ratings_history.csv"
            pd.DataFrame([
                {"game_id": "old", "date": "12/02/2026", "tip_time": "7:00 PM ET",
                 "home_team": "Team A", "away_team": "Team B", "status": "final",
                 "home_score": 80, "away_score": 70},
            ]).to_csv(schedule, index=False)
            pd.DataFrame([
                {"team": "Team A", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "adjoe": 110, "adjde": 95, "adjt": 68},
                {"team": "Team B", "season": 2027, "observed_at_utc": "2026-12-04T15:00:00Z",
                 "adjoe": 100, "adjde": 105, "adjt": 66},
            ]).to_csv(history_path, index=False)

            rows, summary = evaluate_ratings_history_backtest(schedule, history_path)
            self.assertTrue(rows.empty)
            self.assertEqual(summary["status"], "ARCHIVE_NOT_YET_COVERING_SETTLED_GAMES")
            self.assertEqual(summary["games_before_archive_start"], 1)
            self.assertEqual(summary["missing_snapshots"], 0)


if __name__ == "__main__":
    unittest.main()

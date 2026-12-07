import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from collectors.historical_the_odds_api import (
    append_historical_rows,
    build_snapshot_schedule,
    estimate_historical_credits,
    fetch_historical_snapshot,
    run_historical_backfill,
)


class HistoricalOddsBackfillTests(unittest.TestCase):
    def test_snapshot_schedule_uses_inclusive_dates_and_eastern_hours(self):
        values = build_snapshot_schedule(
            date(2026, 12, 1), date(2026, 12, 2), snapshot_hours_et=(11, 19)
        )
        self.assertEqual(len(values), 4)
        self.assertEqual(values[0].isoformat(), "2026-12-01T16:00:00+00:00")
        self.assertEqual(values[1].isoformat(), "2026-12-02T00:00:00+00:00")

    def test_default_snapshot_schedule_is_hourly_for_strict_pregame_selection(self):
        values = build_snapshot_schedule("2026-12-01", "2026-12-01")
        self.assertEqual(len(values), 13)
        self.assertEqual(values[0].isoformat(), "2026-12-01T15:00:00+00:00")
        self.assertEqual(values[-1].isoformat(), "2026-12-02T03:00:00+00:00")
        self.assertEqual(
            estimate_historical_credits(len(values), markets=("h2h", "spreads", "totals")),
            390,
        )

    def test_one_day_default_backfill_dry_run_uses_hourly_credit_budget(self):
        from collectors.historical_the_odds_api import run_historical_backfill
        result = run_historical_backfill(
            api_key="",
            start_date="2026-12-01",
            end_date="2026-12-01",
        )
        self.assertEqual(result["status"], "DRY_RUN_NO_API_CALLS")
        self.assertEqual(result["snapshot_requests"], 13)
        self.assertEqual(result["estimated_max_credits"], 390)
        self.assertEqual(result["max_credits"], 3900)

    def test_snapshot_schedule_rejects_invalid_or_reversed_ranges(self):
        with self.assertRaises(ValueError):
            build_snapshot_schedule("2026-12-02", "2026-12-01")
        with self.assertRaises(ValueError):
            build_snapshot_schedule("2026-12-01", "2026-12-01", (11, 11))
        with self.assertRaises(ValueError):
            build_snapshot_schedule("2026-12-01", "2026-12-01", (24,))

    def test_credit_estimate_is_ten_per_market_region_and_snapshot(self):
        self.assertEqual(
            estimate_historical_credits(4, markets=("h2h", "spreads", "totals"), regions="us"),
            120,
        )
        self.assertEqual(
            estimate_historical_credits(2, markets=("h2h",), regions="us,uk"),
            40,
        )

    @patch("collectors.historical_the_odds_api.get_json")
    def test_fetch_historical_snapshot_normalizes_and_keeps_only_strict_pregame_quotes(self, mock_get):
        mock_get.return_value = {
            "timestamp": "2026-12-04T20:00:00Z",
            "previous_timestamp": "2026-12-04T19:55:00Z",
            "next_timestamp": "2026-12-04T20:05:00Z",
            "data": [
                {
                    "id": "pregame",
                    "commence_time": "2026-12-04T23:00:00Z",
                    "home_team": "Home",
                    "away_team": "Away",
                    "bookmakers": [{
                        "title": "Book",
                        "markets": [{
                            "key": "h2h",
                            "last_update": "2026-12-04T19:59:00Z",
                            "outcomes": [
                                {"name": "Home", "price": -120},
                                {"name": "Away", "price": 100},
                            ],
                        }],
                    }],
                },
                {
                    "id": "already-started",
                    "commence_time": "2026-12-04T19:50:00Z",
                    "home_team": "Started Home",
                    "away_team": "Started Away",
                    "bookmakers": [{
                        "title": "Book",
                        "markets": [{
                            "key": "h2h",
                            "last_update": "2026-12-04T19:45:00Z",
                            "outcomes": [
                                {"name": "Started Home", "price": -120},
                                {"name": "Started Away", "price": 100},
                            ],
                        }],
                    }],
                },
            ],
        }
        rows, meta = fetch_historical_snapshot("secret", "2026-12-04T20:00:00Z", markets=("h2h",))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row["source"] == "The Odds API historical" for row in rows))
        self.assertTrue(all(row["historical_snapshot_at"] == "2026-12-04T20:00:00+00:00" for row in rows))
        self.assertEqual(meta["post_tip_or_invalid_snapshot_rows_excluded"], 2)
        params = mock_get.call_args.kwargs["params"]
        self.assertEqual(params["markets"], "h2h")
        self.assertEqual(params["date"], "2026-12-04T20:00:00Z")
        self.assertNotIn("secret", repr(meta))

    @patch("collectors.historical_the_odds_api.get_json")
    def test_missing_provider_timestamps_are_excluded_instead_of_fabricated(self, mock_get):
        mock_get.return_value = {
            "timestamp": "2026-12-04T20:00:00Z",
            "data": [{
                "id": "no-market-time",
                "commence_time": "2026-12-04T23:00:00Z",
                "home_team": "Home",
                "away_team": "Away",
                "bookmakers": [{
                    "title": "Book",
                    "markets": [{
                        "key": "h2h",
                        "outcomes": [
                            {"name": "Home", "price": -120},
                            {"name": "Away", "price": 100},
                        ],
                    }],
                }],
            }],
        }
        rows, meta = fetch_historical_snapshot("secret", "2026-12-04T20:00:00Z", markets=("h2h",))
        self.assertEqual(rows, [])
        self.assertEqual(meta["missing_tip_or_provider_timestamp_rows_excluded"], 2)

    @patch("collectors.historical_the_odds_api.get_json")
    def test_dry_run_and_credit_guard_make_no_provider_calls(self, mock_get):
        result = run_historical_backfill(
            "secret", "2026-12-01", "2026-12-02",
            snapshot_hours_et="11,19", max_credits=120, execute=False,
        )
        self.assertEqual(result["status"], "DRY_RUN_NO_API_CALLS")
        self.assertEqual(result["snapshot_requests"], 4)
        self.assertEqual(result["estimated_max_credits"], 120)
        mock_get.assert_not_called()
        with self.assertRaises(ValueError):
            run_historical_backfill(
                "secret", "2026-12-01", "2026-12-02",
                snapshot_hours_et="11,19", max_credits=119, execute=True,
            )
        mock_get.assert_not_called()

    def test_append_deduplicates_replays_but_retains_distinct_snapshots(self):
        row = {
            "game_id": "g1", "book": "Book", "period": "ft", "market": "moneyline",
            "side": "home", "line": None, "odds": -120,
            "captured_at": "2026-12-04T19:59:00+00:00",
            "historical_snapshot_at": "2026-12-04T20:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds_history.csv"
            first = append_historical_rows(path, [row])
            replay = append_historical_rows(path, [row])
            later = dict(row, historical_snapshot_at="2026-12-04T20:05:00+00:00")
            second = append_historical_rows(path, [later])
            frame = pd.read_csv(path)
        self.assertEqual(first["total_rows"], 1)
        self.assertEqual(replay["duplicates_removed"], 1)
        self.assertEqual(second["total_rows"], 2)
        self.assertEqual(len(frame), 2)

    def test_execute_requires_key_before_any_provider_call(self):
        with self.assertRaises(ValueError):
            run_historical_backfill(
                "", "2026-12-01", "2026-12-01",
                snapshot_hours_et="11", max_credits=30, execute=True,
            )


    @patch("collectors.historical_the_odds_api.get_json")
    def test_rejects_snapshot_later_than_requested_as_of_time(self, mock_get):
        mock_get.return_value = {
            "timestamp": "2026-12-04T20:05:00Z",
            "data": [],
        }
        with self.assertRaises(ValueError):
            fetch_historical_snapshot("secret", "2026-12-04T20:00:00Z", markets=("h2h",))

    @patch("collectors.historical_the_odds_api.get_json")
    def test_excludes_quote_updated_after_archived_snapshot(self, mock_get):
        mock_get.return_value = {
            "timestamp": "2026-12-04T20:00:00Z",
            "data": [{
                "id": "future-market-update",
                "commence_time": "2026-12-04T23:00:00Z",
                "home_team": "Home",
                "away_team": "Away",
                "bookmakers": [{
                    "title": "Book",
                    "markets": [{
                        "key": "h2h",
                        "last_update": "2026-12-04T20:01:00Z",
                        "outcomes": [
                            {"name": "Home", "price": -120},
                            {"name": "Away", "price": 100},
                        ],
                    }],
                }],
            }],
        }
        rows, meta = fetch_historical_snapshot("secret", "2026-12-04T20:00:00Z", markets=("h2h",))
        self.assertEqual(rows, [])
        self.assertEqual(meta["post_tip_or_invalid_snapshot_rows_excluded"], 2)


if __name__ == "__main__":
    unittest.main()

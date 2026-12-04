import tempfile
import unittest
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

import pandas as pd

from collectors.odds_cache import load_same_day_odds


class OddsCacheTests(unittest.TestCase):
    def test_accepts_recent_same_day_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-03T21:30:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            cached = load_same_day_odds(path, now, max_age_hours=2)
            self.assertIsNotNone(cached)
            self.assertEqual(len(cached["rows"]), 1)
            self.assertAlmostEqual(cached["age_hours"], 0.5)

    def test_decision_freshness_window_rejects_older_than_45_minute_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-03T20:12:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            self.assertIsNone(load_same_day_odds(path, now, max_age_hours=0.75))

    def test_returns_engine_observation_timestamp_from_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-03T21:30:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            (Path(tmp) / "odds_meta.json").write_text(
                json.dumps({"observed_at_utc": "2026-12-03T21:45:00+00:00"}),
                encoding="utf-8",
            )
            cached = load_same_day_odds(path, now, max_age_hours=2)
            self.assertEqual(cached["observed_at"], "2026-12-03T21:45:00+00:00")

    def test_ignores_stale_or_future_engine_observation_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-03T21:30:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            (Path(tmp) / "odds_meta.json").write_text(
                json.dumps({"observed_at_utc": "2026-12-03T18:00:00+00:00"}),
                encoding="utf-8",
            )
            cached = load_same_day_odds(path, now, max_age_hours=2)
            self.assertIsNone(cached["observed_at"])

    def test_parses_mixed_precision_provider_capture_timestamps(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([
                {
                    "game_id": 1, "captured_at": "2026-12-03T21:59:59.123456Z",
                    "home_team": "A", "away_team": "B", "odds": 1.9,
                },
                {
                    "game_id": 2, "captured_at": "2026-12-03T21:30:00Z",
                    "home_team": "C", "away_team": "D", "odds": 1.9,
                },
            ]).to_csv(path, index=False)
            cached = load_same_day_odds(path, now, max_age_hours=2)
        self.assertEqual(len(cached["rows"]), 2)
        self.assertLess(cached["age_hours"], 0.01)

    def test_rejects_previous_day_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 3, 22, 0, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-02T19:00:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            self.assertIsNone(load_same_day_odds(path, now, max_age_hours=24))

    def test_accepts_fresh_cache_across_utc_midnight(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "odds.csv"
            now = datetime(2026, 12, 4, 0, 30, tzinfo=timezone.utc)
            pd.DataFrame([{
                "game_id": 1, "captured_at": "2026-12-03T23:59:00Z",
                "home_team": "A", "away_team": "B", "odds": 1.9,
            }]).to_csv(path, index=False)
            cached = load_same_day_odds(path, now, max_age_hours=2)
            self.assertIsNotNone(cached)
            self.assertEqual(cached["rows"][0]["odds_format"], "decimal")



    def test_rate_limit_attempt_blocks_retries_for_six_hours(self):
        from collectors.odds_cache import load_odds_attempt, save_odds_attempt
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hoopsapi_attempt.json"
            now = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
            save_odds_attempt(path, now=now, status="RATE_LIMITED", error="429 Too Many Requests")
            recent, age = load_odds_attempt(path, now=now + timedelta(hours=2))
            self.assertIsNotNone(recent)
            self.assertEqual(recent["status"], "RATE_LIMITED")
            self.assertAlmostEqual(age, 120)
            expired, _ = load_odds_attempt(path, now=now + timedelta(hours=6))
            self.assertIsNone(expired)

    def test_transient_error_uses_shorter_one_hour_cooldown(self):
        from collectors.odds_cache import load_odds_attempt, save_odds_attempt
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hoopsapi_attempt.json"
            now = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
            save_odds_attempt(path, now=now, status="ERROR", error="timeout")
            recent, _ = load_odds_attempt(path, now=now + timedelta(minutes=30))
            self.assertIsNotNone(recent)
            expired, _ = load_odds_attempt(path, now=now + timedelta(hours=1))
            self.assertIsNone(expired)

    def test_successful_attempt_never_blocks_future_refresh(self):
        from collectors.odds_cache import load_odds_attempt, save_odds_attempt
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hoopsapi_attempt.json"
            now = datetime(2026, 12, 4, 18, 0, tzinfo=timezone.utc)
            save_odds_attempt(path, now=now, status="OK")
            recent, _ = load_odds_attempt(path, now=now + timedelta(minutes=1))
            self.assertIsNone(recent)


if __name__ == "__main__":
    unittest.main()

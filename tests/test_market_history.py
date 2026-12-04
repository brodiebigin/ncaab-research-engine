import tempfile
import unittest
from pathlib import Path

from collectors.market_history import append_and_compare


class MarketHistoryTests(unittest.TestCase):
    def _row(self, line, odds, captured_at=None, odds_format="decimal"):
        row = {
            "game_id": "g1", "book": "Book A", "period": "ft",
            "market": "spread", "side": "home", "line": line, "odds": odds,
            "odds_format": odds_format, "home_team": "Home U", "away_team": "Away U",
        }
        if captured_at is not None:
            row["captured_at"] = captured_at
        return row

    def test_records_line_price_and_timestamp_deltas(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            append_and_compare(
                [self._row(-3.5, 1.91, "2026-12-04T01:00:00Z")],
                path, "2026-12-04T01:00:00Z",
            )
            changes, history = append_and_compare(
                [self._row(-4.5, 1.95, "2026-12-04T01:20:00Z")],
                path, "2026-12-04T01:20:00Z",
            )
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["line_change"], -1.0)
        self.assertAlmostEqual(changes[0]["odds_change_same_format"], 0.04)
        self.assertEqual(changes[0]["elapsed_minutes"], 20.0)
        self.assertEqual(changes[0]["source_timestamp_basis"], "PROVIDER_CAPTURE_TIMESTAMPS_PRESENT")
        self.assertEqual(len(history), 2)

    def test_matches_numeric_history_game_ids_to_string_provider_ids(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            previous = self._row(-3.5, 1.91, "2026-12-04T01:00:00Z")
            previous["game_id"] = 6654944
            current = self._row(-4.5, 1.95, "2026-12-04T01:20:00Z")
            current["game_id"] = "6654944"
            append_and_compare([previous], path, "2026-12-04T01:00:00Z")
            changes, history = append_and_compare(
                [current], path, "2026-12-04T01:20:00Z"
            )
        self.assertEqual(len(changes), 1)
        self.assertEqual(changes[0]["line_change"], -1.0)
        self.assertEqual(changes[0]["game_id"], "6654944")
        self.assertEqual(len(history), 2)

    def test_does_not_subtract_different_odds_formats(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            append_and_compare([self._row(-3.5, 1.91, odds_format="decimal")], path, "2026-12-04T01:00:00Z")
            changes, _ = append_and_compare([self._row(-3.5, -110, odds_format="american")], path, "2026-12-04T01:05:00Z")
        self.assertIsNone(changes[0]["odds_change_same_format"])

    def test_blank_provider_timestamps_are_treated_as_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            append_and_compare([self._row(2.5, 1.91, captured_at="")], path, "2026-12-04T01:00:00Z")
            changes, _ = append_and_compare([self._row(3.0, 1.91, captured_at="")], path, "2026-12-04T01:10:00Z")
        self.assertEqual(changes[0]["source_timestamp_basis"], "ENGINE_OBSERVATION_TIMESTAMPS_ONLY")

    def test_marks_engine_observation_only_when_provider_timestamps_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.csv"
            append_and_compare([self._row(2.5, 1.91)], path, "2026-12-04T01:00:00Z")
            changes, _ = append_and_compare([self._row(3.0, 1.91)], path, "2026-12-04T01:10:00Z")
        self.assertEqual(changes[0]["source_timestamp_basis"], "ENGINE_OBSERVATION_TIMESTAMPS_ONLY")
        self.assertEqual(changes[0]["elapsed_minutes"], 10.0)


if __name__ == "__main__":
    unittest.main()

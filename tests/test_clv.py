import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from app.clv import update_clv_file


class CLVTests(unittest.TestCase):
    def _run(self, ticket, history):
        with tempfile.TemporaryDirectory() as directory:
            tracker_path = Path(directory) / "tickets.csv"
            history_path = Path(directory) / "odds_history.csv"
            pd.DataFrame([ticket]).to_csv(tracker_path, index=False)
            pd.DataFrame(history).to_csv(history_path, index=False)
            updates = update_clv_file(
                tracker_path, history_path,
                datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc),
            )
            return updates, pd.read_csv(tracker_path).iloc[0].to_dict()

    def _history(self, market, side, line, odds, home="Home U", away="Away U"):
        return {
            "game_id": "provider-1", "date": "2026-12-04T03:00:00Z",
            "home_team": home, "away_team": away, "book": "fanduel",
            "period": "ft", "market": market, "side": side, "line": line,
            "odds": odds, "observed_at": "2026-12-04T02:50:00Z",
        }

    def test_away_spread_clv_uses_selected_team_line(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "spread", "period": "ft", "side": "away", "line": 4.5,
            "line_convention": "selected_side", "book": "FanDuel",
            "odds": -110, "odds_format": "american",
        }
        updates, row = self._run(ticket, [self._history("spread", "away", -4.5, 1.91)])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["closing_line"]), 4.5)
        self.assertAlmostEqual(float(row["clv"]), 0.0)
        self.assertEqual(row["clv_type"], "points")

    def test_over_total_clv_is_positive_when_close_moves_up(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "total", "period": "ft", "side": "over", "line": 144.5,
            "book": "FanDuel", "odds": -110, "odds_format": "american",
        }
        updates, row = self._run(ticket, [self._history("total", "over", 146.5, 1.91)])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["clv"]), 2.0)

    def test_moneyline_clv_compares_implied_probabilities(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "FanDuel", "odds": -110, "odds_format": "american",
        }
        updates, row = self._run(ticket, [self._history("moneyline", "home", None, 1.8)])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["clv"]), (1/1.8) - (110/210), places=5)
        self.assertEqual(row["clv_type"], "raw_implied_probability")


if __name__ == "__main__":
    unittest.main()

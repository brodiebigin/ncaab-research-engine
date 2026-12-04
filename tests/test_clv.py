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
            "odds": odds, "odds_format": "decimal", "observed_at": "2026-12-04T02:50:00Z",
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

    def test_cross_book_moneyline_clv_normalizes_mixed_odds_formats(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "UnavailableBook", "odds": -110, "odds_format": "american",
        }
        decimal = self._history("moneyline", "home", None, 2.0)
        decimal["book"] = "BookDecimal"
        american = self._history("moneyline", "home", None, -105)
        american.update({"book": "BookAmerican", "odds_format": "american"})
        updates, row = self._run(ticket, [decimal, american])
        expected_close_probability = ((1 / 2.0) + (105 / 205)) / 2
        expected_ticket_probability = 110 / 210
        self.assertEqual(updates, 1)
        self.assertEqual(row["closing_odds_format"], "MIXED")
        self.assertTrue(pd.isna(row["closing_odds"]))
        self.assertAlmostEqual(float(row["closing_implied_probability"]), expected_close_probability)
        self.assertAlmostEqual(
            float(row["clv"]),
            expected_close_probability - expected_ticket_probability,
            places=5,
        )

    def test_unknown_source_without_odds_format_is_not_assumed_american(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "FanDuel", "odds": -110, "odds_format": "american",
        }
        quote = self._history("moneyline", "home", None, 1.8)
        quote["source"] = "UnidentifiedFeed"
        quote.pop("odds_format")
        updates, _ = self._run(ticket, [quote])
        self.assertEqual(updates, 0)

    def test_moneyline_clv_compares_implied_probabilities(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "FanDuel", "odds": -110, "odds_format": "american",
        }
        legacy_quote = self._history("moneyline", "home", None, 1.8)
        legacy_quote["source"] = "HoopsAPI"
        legacy_quote.pop("odds_format")  # Legacy odds_history.csv stores HoopsAPI prices as decimal.
        updates, row = self._run(ticket, [legacy_quote])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["clv"]), (1/1.8) - (110/210), places=5)
        self.assertEqual(row["closing_odds_format"], "decimal")
        self.assertAlmostEqual(float(row["closing_implied_probability"]), 1/1.8)
        self.assertEqual(row["clv_type"], "raw_implied_probability")

    def test_malformed_and_nonfinite_prices_are_ignored_without_crashing(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "UnavailableBook", "odds": -110, "odds_format": "american",
        }
        malformed = self._history("moneyline", "home", None, "not-a-price")
        malformed.update({"book": "Malformed", "source": "HoopsAPI"})
        infinite = self._history("moneyline", "home", None, float("inf"))
        infinite.update({"book": "Infinite", "source": "HoopsAPI"})
        valid = self._history("moneyline", "home", None, 2.0)
        valid.update({"book": "Valid", "source": "HoopsAPI"})
        updates, row = self._run(ticket, [malformed, infinite, valid])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["closing_implied_probability"]), 0.5)

    def test_malformed_market_lines_are_ignored_without_crashing(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "total", "period": "ft", "side": "over", "line": 144.5,
            "book": "UnavailableBook", "odds": -110, "odds_format": "american",
        }
        malformed = self._history("total", "over", "bad-line", 1.9)
        malformed["book"] = "Malformed"
        valid = self._history("total", "over", 146.5, 1.9)
        valid["book"] = "Valid"
        updates, row = self._run(ticket, [malformed, valid])
        self.assertEqual(updates, 1)
        self.assertAlmostEqual(float(row["closing_line"]), 146.5)
        self.assertAlmostEqual(float(row["clv"]), 2.0)

    def test_malformed_ticket_line_is_skipped_without_crashing(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "total", "period": "ft", "side": "over", "line": "bad-line",
            "book": "FanDuel", "odds": -110, "odds_format": "american",
        }
        updates, _ = self._run(ticket, [self._history("total", "over", 146.5, 1.9)])
        self.assertEqual(updates, 0)


if __name__ == "__main__":
    unittest.main()

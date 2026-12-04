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

    def test_finite_but_invalid_prices_are_excluded_from_closing_summary(self):
        ticket = {
            "date": "2026-12-03", "home_team": "Home U", "away_team": "Away U",
            "market": "moneyline", "period": "ft", "side": "home",
            "book": "UnavailableBook", "odds": -110, "odds_format": "american",
        }
        invalid_decimal = self._history("moneyline", "home", None, 1.0)
        invalid_decimal.update({"book": "InvalidDecimal", "source": "HoopsAPI"})
        invalid_american = self._history("moneyline", "home", None, -99)
        invalid_american.update({"book": "InvalidAmerican", "odds_format": "american"})
        valid = self._history("moneyline", "home", None, 2.0)
        valid.update({"book": "Valid", "source": "HoopsAPI"})
        updates, row = self._run(ticket, [invalid_decimal, invalid_american, valid])
        self.assertEqual(updates, 1)
        self.assertEqual(row["closing_odds_format"], "decimal")
        self.assertAlmostEqual(float(row["closing_odds"]), 2.0)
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


    def test_user_parlay_legs_receive_independent_line_clv(self):
        from app.clv import update_ticket_leg_clv_file
        with tempfile.TemporaryDirectory() as directory:
            ticket_path = Path(directory) / "user_placed_tickets.csv"
            history_path = Path(directory) / "odds_history.csv"
            ticket = {
                "ticket_id": "T-CLV", "date": "2026-12-03",
                "leg1_game_id": "game-total", "leg1_home_team": "Home U",
                "leg1_away_team": "Away U", "leg1_market": "total",
                "leg1_side": "over", "leg1_line": 144.5,
                "leg1_line_convention": "selected_side",
                "leg2_game_id": "game-spread", "leg2_home_team": "Home B",
                "leg2_away_team": "Away B", "leg2_market": "spread",
                "leg2_side": "away", "leg2_line": 6.5,
                "leg2_line_convention": "selected_side",
                "result": "pending",
            }
            total_quote = self._history("total", "over", 146.5, 1.91)
            total_quote.update({"home_team": "Home U", "away_team": "Away U", "source": "HoopsAPI"})
            spread_quote = self._history("spread", "away", -4.5, 1.91, home="Home B", away="Away B")
            spread_quote.update({"source": "HoopsAPI", "line_convention": "home_handicap"})
            pd.DataFrame([ticket]).to_csv(ticket_path, index=False)
            pd.DataFrame([total_quote, spread_quote]).to_csv(history_path, index=False)
            updates = update_ticket_leg_clv_file(
                ticket_path, history_path,
                datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc),
            )
            self.assertEqual(updates, 2)
            row = pd.read_csv(ticket_path).iloc[0]
            self.assertAlmostEqual(float(row["leg1_clv"]), 2.0)
            self.assertAlmostEqual(float(row["leg2_clv"]), 2.0)
            self.assertEqual(row["leg1_clv_type"], "points")
            self.assertEqual(row["leg2_clv_type"], "points")
            self.assertTrue(pd.notna(row["leg1_closing_snapshot_at"]))
            self.assertTrue(pd.notna(row["leg2_closing_snapshot_at"]))

    def test_user_moneyline_leg_without_entry_price_keeps_close_context_but_no_clv(self):
        from app.clv import update_ticket_leg_clv_file
        with tempfile.TemporaryDirectory() as directory:
            ticket_path = Path(directory) / "user_placed_tickets.csv"
            history_path = Path(directory) / "odds_history.csv"
            ticket = {
                "ticket_id": "T-ML", "date": "2026-12-03",
                "leg1_game_id": "game-ml", "leg1_home_team": "Home U",
                "leg1_away_team": "Away U", "leg1_market": "moneyline",
                "leg1_side": "away", "leg1_odds": None, "result": "pending",
            }
            quote = self._history("moneyline", "away", None, 2.0)
            quote["source"] = "HoopsAPI"
            pd.DataFrame([ticket]).to_csv(ticket_path, index=False)
            pd.DataFrame([quote]).to_csv(history_path, index=False)
            updates = update_ticket_leg_clv_file(
                ticket_path, history_path,
                datetime(2026, 12, 4, 4, 0, tzinfo=timezone.utc),
            )
            self.assertEqual(updates, 1)
            row = pd.read_csv(ticket_path).iloc[0]
            self.assertTrue(pd.notna(row["leg1_closing_implied_probability"]))
            self.assertTrue(pd.isna(row["leg1_clv"]))

if __name__ == "__main__":
    unittest.main()

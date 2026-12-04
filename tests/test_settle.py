import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from app.settle import settle_all, settle_file, _profit, _game_key, _settle


class HistoricalSettlementTests(unittest.TestCase):
    def test_game_id_numeric_formats_match(self):
        self.assertEqual(_game_key(123.0), "123")
        self.assertEqual(_game_key("123"), "123")
    def test_spread_settlement_uses_selected_team_line(self):
        score = {"home_score": 78, "away_score": 76}
        self.assertEqual(_settle({"market":"spread","side":"away","line":3.5}, score), "win")
        self.assertEqual(_settle({"market":"spread","side":"home","line":-3.5}, score), "loss")
        self.assertEqual(_settle({"market":"spread","side":"away","line":2.0}, score), "push")
        self.assertEqual(_settle({"market":"spread","side":"away","line":-3.5,
                                  "line_convention":"home_handicap"}, score), "win")

    def test_missing_spread_or_total_line_is_not_settled_as_loss(self):
        score = {"home_score": 80, "away_score": 70}
        self.assertIsNone(_settle({"market":"spread","side":"home","line":None}, score))
        self.assertIsNone(_settle({"market":"total","side":"over","line":None}, score))
        self.assertIsNone(_settle({"market":"total","side":"invalid","line":145.5}, score))

    def test_team_total_settlement(self):
        score = {"home_score": 82, "away_score": 61}
        self.assertEqual(_settle({"market":"team_total_home","side":"over","line":80.5}, score), "win")
        self.assertEqual(_settle({"market":"team_total_away","side":"under","line":62.5}, score), "win")
        self.assertEqual(_settle({"market":"team_total_away","side":"over","line":61.0}, score), "push")

    def test_settlement_falls_back_to_verified_matchup_when_provider_id_differs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, tracker = root / "data", root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 999, "status": "final", "home_team": "VCU",
                "away_team": "Coppin St.", "home_score": 80, "away_score": 55,
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "date": "2026-12-03", "game_id": 1641409811,
                "home_team": "VCU", "away_team": "Coppin State",
                "market": "spread", "side": "home", "line": -20.5,
                "odds": 1.91, "odds_format": "decimal", "stake_units": 1.0,
                "result": "pending", "profit_units": 0.0,
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")

    def test_zero_zero_false_final_is_not_settled_by_id_or_pair(self):
        from app.settle import _valid_final_score
        self.assertFalse(_valid_final_score({"home_score": 0, "away_score": 0}))
        self.assertFalse(_valid_final_score({"home_score": None, "away_score": 70}))
        self.assertTrue(_valid_final_score({"home_score": 1, "away_score": 2}))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data, tracker = root / "data", root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 123, "status": "final", "home_team": "Home U",
                "away_team": "Away U", "home_score": 0, "away_score": 0,
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "game_id": 123, "home_team": "Home U", "away_team": "Away U",
                "market": "moneyline", "side": "home", "odds": -110,
                "stake_units": 1.0, "result": "pending",
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(updates, [])
            settled = pd.read_csv(tracker / "official_picks.csv")
            self.assertEqual(settled.loc[0, "result"], "pending")

    def test_decimal_odds_profit(self):
        self.assertAlmostEqual(_profit(0.5, 1.91, "win", "decimal"), 0.455, places=6)
        self.assertAlmostEqual(_profit(0.5, 1.91, "loss", "decimal"), -0.5, places=6)

    def test_invalid_profit_inputs_are_rejected(self):
        for odds in (0, -99, 99, float("inf"), float("nan"), "bad-price"):
            with self.subTest(odds=odds):
                with self.assertRaises(ValueError):
                    _profit(1.0, odds, "win", "american")
        with self.assertRaises(ValueError):
            _profit(1.0, 1.0, "win", "decimal")
        with self.assertRaises(ValueError):
            _profit(-0.5, -110, "win", "american")
        with self.assertRaises(ValueError):
            _profit(float("inf"), -110, "win", "american")

    def test_malformed_market_line_is_not_settled(self):
        score = {"home_score": 80, "away_score": 70}
        self.assertIsNone(_settle({"market": "total", "side": "over", "line": "bad-line"}, score))
        self.assertIsNone(_settle({"market": "spread", "side": "home", "line": float("inf")}, score))

    def test_invalid_price_does_not_abort_verified_pick_settlement(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "official_picks.csv"
            pd.DataFrame([{
                "game_id": "g1", "market": "moneyline", "side": "home",
                "odds": -99, "odds_format": "american", "stake_units": 1.0,
                "result": "pending", "profit_units": None,
            }]).to_csv(path, index=False)
            updates = settle_file(
                path, {"g1": {"home_score": 80, "away_score": 70}}
            )
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")
            self.assertIsNone(updates[0]["profit_units"])
            settled = pd.read_csv(path).iloc[0]
            self.assertEqual(settled["result"], "win")
            self.assertTrue(pd.isna(settled["profit_units"]))

    def test_invalid_ticket_price_keeps_ticket_result_and_unknown_profit(self):
        from app.settle import settle_ticket_file
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user_placed_tickets.csv"
            pd.DataFrame([{
                "ticket_id": "T-invalid", "result": "pending",
                "leg1_game_id": "g1", "leg1_market": "moneyline", "leg1_side": "home",
                "leg2_game_id": "g2", "leg2_market": "moneyline", "leg2_side": "home",
                "stake_units": 1.0, "ticket_odds": 1.0, "odds_format": "decimal",
                "profit_units": None,
            }]).to_csv(path, index=False)
            scores = {
                "g1": {"home_score": 80, "away_score": 70},
                "g2": {"home_score": 75, "away_score": 65},
            }
            updates = settle_ticket_file(path, scores)
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")
            self.assertIsNone(updates[0]["profit_units"])
            settled = pd.read_csv(path).iloc[0]
            self.assertEqual(settled["result"], "win")
            self.assertTrue(pd.isna(settled["profit_units"]))

    def test_performance_summary_does_not_report_partial_net_units(self):
        from app.settle import performance_summary
        with tempfile.TemporaryDirectory() as tmp:
            tracker = Path(tmp)
            pd.DataFrame([
                {"result": "win", "profit_units": 1.0, "stake_units": 1.0},
                {"result": "loss", "profit_units": None, "stake_units": 1.0},
            ]).to_csv(tracker / "official_picks.csv", index=False)
            pd.DataFrame([
                {"result": "win", "profit_units": 0.5, "placed_by_user": True},
                {"result": "loss", "profit_units": None, "placed_by_user": True},
            ]).to_csv(tracker / "b_tier_picks.csv", index=False)
            pd.DataFrame([
                {"result": "win", "profit_units": 1.0},
                {"result": "loss", "profit_units": None},
            ]).to_csv(tracker / "user_placed_bets.csv", index=False)
            pd.DataFrame([
                {"result": "win", "profit_units": 2.0},
                {"result": "loss", "profit_units": None},
            ]).to_csv(tracker / "user_placed_tickets.csv", index=False)
            with patch("app.settle.TRACKER", tracker):
                summaries = performance_summary()
            by_bucket = {row["bucket"]: row for row in summaries}
            for bucket in ("Official", "B-tier", "User-placed", "User-placed tickets"):
                self.assertIsNone(by_bucket[bucket]["net_units"], bucket)

    def test_performance_summary_does_not_convert_unknown_profit_to_zero(self):
        from app.settle import performance_summary
        with tempfile.TemporaryDirectory() as tmp:
            tracker = Path(tmp)
            pd.DataFrame([{
                "result": "win", "profit_units": None, "stake_units": 1.0,
            }]).to_csv(tracker / "official_picks.csv", index=False)
            with patch("app.settle.TRACKER", tracker):
                summaries = performance_summary()
            official = next(row for row in summaries if row["bucket"] == "Official")
            self.assertIsNone(official["net_units"])


    def test_uses_persistent_history_for_prior_date_bets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            tracker = root / "tracker"
            data.mkdir()
            tracker.mkdir()
            pd.DataFrame([{
                "game_id": 123, "status": "final", "home_score": 78,
                "away_score": 70, "date": "12/02/2026"
            }]).to_csv(data / "schedule_history.csv", index=False)
            pd.DataFrame([{
                "date": "12/02/2026", "game_id": 123, "market": "spread",
                "side": "home", "line": -3.5, "odds": -110,
                "stake_units": 1.0, "result": "pending", "profit_units": 0.0
            }]).to_csv(tracker / "official_picks.csv", index=False)
            for name, headers in [
                ("b_tier_picks.csv", ["game_id", "result", "placed_by_user"]),
                ("user_placed_bets.csv", ["game_id", "result"]),
            ]:
                pd.DataFrame(columns=headers).to_csv(tracker / name, index=False)
            with patch("app.settle.DATA", data), patch("app.settle.TRACKER", tracker):
                updates = settle_all()
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "win")
            settled = pd.read_csv(tracker / "official_picks.csv")
            self.assertEqual(settled.loc[0, "result"], "win")
            self.assertAlmostEqual(settled.loc[0, "profit_units"], 100/110, places=4)


    def test_parlay_ticket_settles_once_with_unknown_profit_when_stake_and_odds_missing(self):
        from app.settle import settle_ticket_file
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "user_placed_tickets.csv"
            pd.DataFrame([{
                "ticket_id": "T-1", "result": "pending",
                "leg1_game_id": "game-a", "leg1_home_team": "Le Moyne",
                "leg1_away_team": "Binghamton", "leg1_market": "total",
                "leg1_side": "over", "leg1_line": 137.5,
                "leg1_line_convention": "selected_side",
                "leg2_game_id": "game-b", "leg2_home_team": "Green Bay",
                "leg2_away_team": "NIU", "leg2_market": "spread",
                "leg2_side": "away", "leg2_line": 6.5,
                "leg2_line_convention": "selected_side",
                "stake_units": None, "ticket_odds": None, "profit_units": None,
            }]).to_csv(path, index=False)
            scores = {
                "game-a": {"home_score": 59, "away_score": 60},
                "game-b": {"home_score": 71, "away_score": 74},
            }
            updates = settle_ticket_file(path, scores)
            self.assertEqual(len(updates), 1)
            self.assertEqual(updates[0]["result"], "loss")
            self.assertEqual(updates[0]["leg_results"], "leg1:loss|leg2:win")
            self.assertIsNone(updates[0]["profit_units"])
            settled = pd.read_csv(path)
            self.assertEqual(settled.loc[0, "result"], "loss")
            self.assertTrue(pd.isna(settled.loc[0, "profit_units"]))

    def test_winning_two_leg_ticket_and_ticket_performance_are_not_leg_counted(self):
        from app.settle import settle_ticket_file, performance_summary
        with tempfile.TemporaryDirectory() as tmp:
            tracker = Path(tmp)
            path = tracker / "user_placed_tickets.csv"
            pd.DataFrame([{
                "ticket_id": "T-2", "result": "pending",
                "leg1_game_id": "game-a", "leg1_home_team": "Le Moyne",
                "leg1_away_team": "Binghamton", "leg1_market": "spread",
                "leg1_side": "away", "leg1_line": 5.5,
                "leg1_line_convention": "selected_side",
                "leg2_game_id": "game-b", "leg2_home_team": "Green Bay",
                "leg2_away_team": "NIU", "leg2_market": "spread",
                "leg2_side": "away", "leg2_line": 3.5,
                "leg2_line_convention": "selected_side",
                "stake_units": None, "ticket_odds": None, "profit_units": None,
            }]).to_csv(path, index=False)
            scores = {
                "game-a": {"home_score": 59, "away_score": 60},
                "game-b": {"home_score": 71, "away_score": 74},
            }
            settle_ticket_file(path, scores)
            with patch("app.settle.TRACKER", tracker):
                summaries = performance_summary()
            ticket_summary = next(x for x in summaries if x["bucket"] == "User-placed tickets")
            self.assertEqual((ticket_summary["wins"], ticket_summary["losses"]), (1, 0))
            self.assertIsNone(ticket_summary["net_units"])

if __name__ == "__main__":
    unittest.main()

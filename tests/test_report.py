import tempfile
import unittest
from pathlib import Path

from reports.render import render_report


class ReportTicketOutcomeTests(unittest.TestCase):
    def test_report_shows_ticket_once_and_does_not_invent_profit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "daily_report.md"
            render_report(
                path, [], [], [], [], [], [], [], [], [],
                backtest_summary={"games": 23, "experimental_v2_games": 21},
                backtest_outliers=[{
                    "model_version": "original_baseline_v1", "metric": "total",
                    "game_id": "g1", "date": "2026-12-03", "tip_time": "7:00 PM ET",
                    "matchup": "Binghamton @ Le Moyne", "projected": 149.1,
                    "actual": 119.0, "signed_error": -30.1, "absolute_error": 30.1,
                    "score_source": "NCAA scoreboard",
                }],
                user_tickets=[{
                    "date": "2026-12-03",
                    "ticket_id": "2026-12-03-T2",
                    "ticket_type": "parlay",
                    "description": "NIU +3.5 / Binghamton +5.5",
                    "result": "win",
                    "leg_results": "leg1:win|leg2:win",
                    "stake_units": "",
                    "ticket_odds": "",
                    "ticket_price_text": "",
                    "profit_units": "",
                    "leg1_closing_line": 146.5, "leg1_clv": 2.0, "leg1_clv_type": "points",
                    "leg2_closing_line": 4.5, "leg2_clv": 2.0, "leg2_clv_type": "points",
                    "leg3_closing_line": 145.5, "leg3_clv": 1.0, "leg3_clv_type": "points",
                    "leg4_closing_line": 7.5, "leg4_clv": 1.0, "leg4_clv_type": "points",
                }],
            )
            report = path.read_text(encoding="utf-8")
            self.assertIn("User-placed ticket outcomes", report)
            self.assertIn("NIU +3.5 / Binghamton +5.5", report)
            self.assertIn("leg1:win|leg2:win", report)
            self.assertIn("leg1_clv", report)
            self.assertIn("leg3_clv", report)
            self.assertIn("leg4_clv", report)
            self.assertIn("points", report)
            self.assertIn("profit and ROI are unknown", report)
            self.assertIn("23 settled pregame games", report)
            self.assertIn("Largest settled projection misses", report)
            self.assertIn("Binghamton @ Le Moyne", report)
            self.assertIn("-30.1", report)
            self.assertNotIn("no settled prediction sample is available yet", report.lower())


if __name__ == "__main__":
    unittest.main()

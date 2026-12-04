import tempfile
import unittest
from pathlib import Path

from reports.render import render_report


class RenderModelVersionTests(unittest.TestCase):
    def test_report_distinguishes_current_v2_from_latest_evaluated_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "report.md"
            projections = [{
                "home_team": "Home", "away_team": "Away",
                "pregame_eligible": True,
                "v2_model": "v2_four_factor_matchup_prior_v1_espn",
            }]
            summary = {
                "games": 24,
                "experimental_v2_latest_version": (
                    "Torvik midpoint plus shrunk offense-defense interaction"
                ),
                "experimental_v2_latest_version_games": 22,
            }
            render_report(
                path, [], [], projections, [], [], [], [], [], [],
                backtest_summary=summary,
                ratings_history_summary={
                    "status": "INSUFFICIENT_SAMPLE",
                    "games": 8,
                    "v2_margin_mae_delta_vs_v1": -0.25,
                    "v2_total_mae_delta_vs_v1": 0.40,
                    "v2_four_factor_games": 6,
                    "v2_four_factor_margin_mae_delta_vs_v1": -0.10,
                },
            )
            report = path.read_text(encoding="utf-8")
        self.assertIn("latest evaluated V2 version Torvik midpoint", report)
        self.assertIn(
            "Current slate V2 model: v2_four_factor_matchup_prior_v1_espn (0 settled games for this version)",
            report,
        )
        self.assertIn("Leakage-safe walk-forward V1/V2 replay", report)
        self.assertIn("v2_margin_mae_delta_vs_v1", report)
        self.assertIn("v2_four_factor_margin_mae_delta_vs_v1", report)


if __name__ == "__main__":
    unittest.main()

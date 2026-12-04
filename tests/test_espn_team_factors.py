import unittest

from collectors.espn_team_factors import parse_event_four_factors


def _team(name, fg, three, ft, oreb, dreb, turnovers):
    return {
        "team": {"displayName": name},
        "statistics": [
            {"name": "fieldGoalsMade-fieldGoalsAttempted", "displayValue": fg},
            {"name": "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "displayValue": three},
            {"name": "freeThrowsMade-freeThrowsAttempted", "displayValue": ft},
            {"name": "offensiveRebounds", "displayValue": str(oreb)},
            {"name": "defensiveRebounds", "displayValue": str(dreb)},
            {"name": "totalTurnovers", "displayValue": str(turnovers)},
        ],
    }


class ESPNTeamFourFactorsTests(unittest.TestCase):
    def test_derives_offensive_and_opponent_defensive_factors(self):
        payload = {
            "header": {"id": "game-1"},
            "boxscore": {"teams": [
                _team("Alpha", "30-60", "8-20", "12-16", 10, 22, 11),
                _team("Beta", "25-58", "6-19", "15-20", 8, 20, 14),
            ]},
        }
        rows = parse_event_four_factors(payload)
        self.assertEqual(len(rows), 2)
        alpha, beta = rows
        self.assertEqual(alpha["team"], "Alpha")
        self.assertEqual(alpha["opponent"], "Beta")
        self.assertAlmostEqual(alpha["efg_pct"], 56.6666667)
        self.assertAlmostEqual(alpha["efg_pct_def"], 48.2758621)
        self.assertAlmostEqual(alpha["to_pct"], 100 * 11 / (60 + 0.475 * 16 + 11))
        self.assertAlmostEqual(alpha["ftr"], 16 / 60)
        self.assertAlmostEqual(alpha["ftr_def"], 20 / 58)
        self.assertAlmostEqual(beta["efg_pct_def"], alpha["efg_pct"])
        self.assertEqual(alpha["event_id"], "game-1")

    def test_rejects_missing_team_or_required_boxscore_stats(self):
        with self.assertRaises(ValueError):
            parse_event_four_factors({"boxscore": {"teams": []}})
        payload = {"boxscore": {"teams": [
            {"team": {"displayName": "Alpha"}, "statistics": []},
            _team("Beta", "25-58", "6-19", "15-20", 8, 20, 14),
        ]}}
        with self.assertRaises(ValueError):
            parse_event_four_factors(payload)


if __name__ == "__main__":
    unittest.main()

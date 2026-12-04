import unittest
import pandas as pd

from collectors.torvik_players import validate_player_stats, PLAYER_COLUMNS


class TorvikPlayerProfileTests(unittest.TestCase):
    def test_validates_player_usage_minutes_and_impact_fields(self):
        rows = []
        for index in range(500):
            rows.append({
                "player_name": f"Player {index}", "team": "Example U",
                "games": 8, "min_pct": 72.5, "usage": 24.0,
                "o_rtg": 118.0, "bpm": 5.2, "rim_pct": 64.0,
            })
        result = validate_player_stats(pd.DataFrame(rows))
        self.assertEqual(len(result), 500)
        self.assertEqual(result.loc[0, "min_pct"], 72.5)
        self.assertEqual(result.loc[0, "usage"], 24.0)
        self.assertEqual(result.loc[0, "bpm"], 5.2)

    def test_maps_headerless_torvik_player_export_columns(self):
        raw = pd.DataFrame([["Player A", "Example U", "ACC"] + ["1"] * (len(PLAYER_COLUMNS) - 3)])
        raw.columns = range(len(PLAYER_COLUMNS))
        raw.columns = PLAYER_COLUMNS
        result = validate_player_stats(pd.concat([raw] * 500, ignore_index=True))
        self.assertEqual(result.loc[0, "player_name"], "Player A")
        self.assertEqual(len(result.columns), len(PLAYER_COLUMNS))

    def test_rejects_missing_core_player_fields(self):
        frame = pd.DataFrame([{"player_name": "Player A", "team": "Example U"}] * 500)
        with self.assertRaises(ValueError):
            validate_player_stats(frame)


if __name__ == "__main__":
    unittest.main()

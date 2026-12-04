import unittest
from io import StringIO
import pandas as pd

from collectors.torvik_players import (
    validate_player_stats, parse_player_stats_csv, PLAYER_COLUMNS,
)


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

    def test_parses_real_headerless_positional_csv_mapping(self):
        values = [""] * len(PLAYER_COLUMNS)
        values[0], values[1], values[2] = "Player A", "Example U", "ACC"
        values[3], values[4], values[5], values[6] = "8", "72.5", "118.0", "24.0"
        values[50] = "5.2"  # BPM position in the declared Torvik schema
        line = ",".join(values)
        result = parse_player_stats_csv("\n".join([line] * 500))
        self.assertEqual(result.loc[0, "player_name"], "Player A")
        self.assertEqual(result.loc[0, "team"], "Example U")
        self.assertEqual(result.loc[0, "min_pct"], 72.5)
        self.assertEqual(result.loc[0, "usage"], 24.0)
        self.assertEqual(result.loc[0, "bpm"], 5.2)
        self.assertEqual(len(result.columns), len(PLAYER_COLUMNS))

    def test_parses_quoted_commas_in_player_names(self):
        values = [""] * len(PLAYER_COLUMNS)
        values[0], values[1], values[2] = "Player, Jr.", "Example U", "ACC"
        values[3], values[4], values[5], values[6] = "8", "72.5", "118.0", "24.0"
        values[50] = "5.2"
        frame = pd.DataFrame([values] * 500)
        raw = frame.to_csv(index=False, header=False)
        result = parse_player_stats_csv(raw)
        self.assertEqual(result.loc[0, "player_name"], "Player, Jr.")

    def test_rejects_unexpected_raw_export_width(self):
        with self.assertRaises(ValueError):
            parse_player_stats_csv(",".join(["x"] * 53) + "\n" + ",".join(["x"] * 53))
        with self.assertRaises(ValueError):
            parse_player_stats_csv(",".join(["x"] * 68) + "\n" + ",".join(["x"] * 68))

    def test_rejects_missing_core_player_fields(self):
        frame = pd.DataFrame([{"player_name": "Player A", "team": "Example U"}] * 500)
        with self.assertRaises(ValueError):
            validate_player_stats(frame)


if __name__ == "__main__":
    unittest.main()

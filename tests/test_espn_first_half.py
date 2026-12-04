import unittest
import tempfile
from pathlib import Path

from collectors.espn_first_half import extract_first_half_scores


def summary(completed=True):
    return {
        "header": {
            "id": "401234567",
            "competitions": [{
                "id": "401234567",
                "status": {"type": {"completed": completed}},
                "competitors": [
                    {
                        "homeAway": "home",
                        "team": {"id": "100", "displayName": "Home University Hawks", "shortDisplayName": "Home University"},
                        "linescores": [
                            {"period": 1, "value": 35},
                            {"period": 2, "value": 42},
                            {"period": 3, "value": 38},
                            {"period": 4, "value": 40},
                        ],
                    },
                    {
                        "homeAway": "away",
                        "team": {"id": "200", "displayName": "Away University Owls", "shortDisplayName": "Away University"},
                        "linescores": [
                            {"period": 1, "value": 31},
                            {"period": 2, "value": 36},
                            {"period": 3, "value": 34},
                            {"period": 4, "value": 39},
                        ],
                    },
                ],
            }],
        }
    }


class ESPNFirstHalfTests(unittest.TestCase):
    def test_uses_first_period_only_and_ignores_second_half(self):
        result = extract_first_half_scores(summary())
        self.assertEqual(result["event_id"], "401234567")
        self.assertEqual(result["home_first_half_score"], 35)
        self.assertEqual(result["away_first_half_score"], 31)
        self.assertEqual(result["home_team_id"], "100")
        self.assertEqual(result["home_team"], "Home University")
        self.assertEqual(result["away_team"], "Away University")


    def test_extracts_completed_scoreboard_event_shape(self):
        event = {
            "id": "401234568",
            "date": "2026-12-03T19:00Z",
            "status": {"type": {"completed": True}},
            "competitions": [{
                "competitors": [
                    {
                        "homeAway": "home",
                        "team": {"id": "100", "displayName": "Home"},
                        "linescores": [
                            {"period": 1, "value": "34"},
                            {"period": 2, "value": "40"},
                            {"period": 3, "value": "38"},
                            {"period": 4, "value": "39"},
                        ],
                    },
                    {
                        "homeAway": "away",
                        "team": {"id": "200", "displayName": "Away"},
                        "linescores": [
                            {"period": "1", "value": "30"},
                            {"period": "2", "value": "35"},
                            {"period": "3", "value": "36"},
                            {"period": "4", "value": "41"},
                        ],
                    },
                ],
            }],
        }
        result = extract_first_half_scores(event)
        self.assertEqual(result["event_id"], "401234568")
        self.assertEqual(result["home_first_half_score"], 34)
        self.assertEqual(result["away_first_half_score"], 30)

    def test_scoreboard_collection_skips_live_and_incomplete_events(self):
        from collectors.espn_first_half import extract_first_half_scores_from_scoreboard
        live = summary(completed=False)
        scoreboard_competition = summary()["header"]["competitions"][0]
        scoreboard_competition.pop("status")
        event = {
            "id": "401234568",
            "status": {"type": {"completed": True}},
            "competitions": [scoreboard_competition],
        }
        payload = {"events": [event, {"id": "live", "status": {"type": {"completed": False}}, "competitions": []}]}
        rows = extract_first_half_scores_from_scoreboard(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event_id"], "401234568")


    def test_rejects_boolean_scores_and_non_boolean_completed_status(self):
        payload = summary()
        payload["header"]["competitions"][0]["competitors"][0]["linescores"][0]["value"] = True
        self.assertIsNone(extract_first_half_scores(payload))
        payload = summary()
        payload["header"]["competitions"][0]["status"]["type"]["completed"] = "false"
        self.assertIsNone(extract_first_half_scores(payload))

    def test_uses_display_value_when_numeric_value_is_missing(self):
        payload = summary()
        line = payload["header"]["competitions"][0]["competitors"][0]["linescores"][0]
        line["value"] = None
        line["displayValue"] = "35"
        result = extract_first_half_scores(payload)
        self.assertEqual(result["home_first_half_score"], 35)

    def test_rejects_live_event(self):
        self.assertIsNone(extract_first_half_scores(summary(completed=False)))

    def test_rejects_missing_period(self):
        payload = summary()
        payload["header"]["competitions"][0]["competitors"][0]["linescores"].pop(1)
        self.assertIsNone(extract_first_half_scores(payload))

    def test_rejects_duplicate_period(self):
        payload = summary()
        payload["header"]["competitions"][0]["competitors"][0]["linescores"].append(
            {"period": 1, "value": 35}
        )
        self.assertIsNone(extract_first_half_scores(payload))

    def test_rejects_invalid_or_negative_score(self):
        payload = summary()
        payload["header"]["competitions"][0]["competitors"][0]["linescores"][0]["value"] = -1
        self.assertIsNone(extract_first_half_scores(payload))

    def test_rejects_incomplete_competition(self):
        self.assertIsNone(extract_first_half_scores({}))
        self.assertIsNone(extract_first_half_scores({"header": {"competitions": []}}))



    def test_archive_appends_team_name_metadata_correction(self):
        from collectors.espn_first_half import append_first_half_results
        row = {
            "event_id": "401234569",
            "date": "2026-12-03T19:00Z",
            "home_team_id": "100",
            "away_team_id": "200",
            "home_team": "Home University Hawks",
            "away_team": "Away University Owls",
            "home_first_half_score": 35,
            "away_first_half_score": 31,
            "source": "ESPN public scoreboard period 1 first-half line score",
            "score_basis": "ESPN_PERIOD_1_FIRST_HALF_ONLY",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "first_half_history_v2.csv"
            first = append_first_half_results(path, [row], "2026-12-04T16:00:00Z")
            normalized = dict(row, home_team="Home University", away_team="Away University")
            second = append_first_half_results(path, [normalized], "2026-12-04T17:00:00Z")
            repeated = append_first_half_results(path, [normalized], "2026-12-04T18:00:00Z")
            self.assertEqual(first["appended"], 1)
            self.assertEqual(second["appended"], 1)
            self.assertEqual(repeated["appended"], 0)
            self.assertEqual(repeated["total_observations"], 2)

    def test_archive_is_idempotent_and_preserves_score_corrections(self):
        from collectors.espn_first_half import append_first_half_results
        row = {
            "event_id": "401234568",
            "date": "2026-12-03T19:00Z",
            "home_team_id": "100",
            "away_team_id": "200",
            "home_team": "Home",
            "away_team": "Away",
            "home_first_half_score": 74,
            "away_first_half_score": 65,
            "source": "ESPN public scoreboard period 1 first-half line score",
            "score_basis": "ESPN_PERIOD_1_FIRST_HALF_ONLY",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "first_half_history_v2.csv"
            first = append_first_half_results(path, [row], "2026-12-04T16:00:00Z")
            second = append_first_half_results(path, [row], "2026-12-04T17:00:00Z")
            corrected = dict(row, home_first_half_score=75)
            third = append_first_half_results(path, [corrected], "2026-12-04T18:00:00Z")
            self.assertEqual(first["appended"], 1)
            self.assertEqual(second["appended"], 0)
            self.assertEqual(third["appended"], 1)
            self.assertEqual(third["total_observations"], 2)
            reverted = append_first_half_results(path, [row], "2026-12-04T19:00:00Z")
            self.assertEqual(reverted["appended"], 1)
            self.assertEqual(reverted["total_observations"], 3)


if __name__ == "__main__":
    unittest.main()

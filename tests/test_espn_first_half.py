import unittest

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
                        "team": {"id": "100", "displayName": "Home"},
                        "linescores": [
                            {"period": 1, "value": 35},
                            {"period": 2, "value": 42},
                            {"period": 3, "value": 38},
                            {"period": 4, "value": 40},
                        ],
                    },
                    {
                        "homeAway": "away",
                        "team": {"id": "200", "displayName": "Away"},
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
    def test_extracts_sum_of_first_two_periods_only(self):
        result = extract_first_half_scores(summary())
        self.assertEqual(result["event_id"], "401234567")
        self.assertEqual(result["home_first_half_score"], 77)
        self.assertEqual(result["away_first_half_score"], 67)
        self.assertEqual(result["home_team_id"], "100")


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
        self.assertEqual(result["home_first_half_score"], 74)
        self.assertEqual(result["away_first_half_score"], 65)

    def test_scoreboard_collection_skips_live_and_incomplete_events(self):
        from collectors.espn_first_half import extract_first_half_scores_from_scoreboard
        live = summary(completed=False)
        event = {
            "id": "401234568",
            "status": {"type": {"completed": True}},
            "competitions": summary()["header"]["competitions"],
        }
        payload = {"events": [event, {"id": "live", "status": {"type": {"completed": False}}, "competitions": []}]}
        rows = extract_first_half_scores_from_scoreboard(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["event_id"], "401234568")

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


if __name__ == "__main__":
    unittest.main()

import unittest
from app.daily import enrich_schedule_context, merge_schedule_sources, schedule_pair_match_ratio


class ScheduleMergeTests(unittest.TestCase):
    def test_keeps_ncaa_ids_and_adds_espn_only_matchups(self):
        ncaa = [{
            "game_id": "ncaa-1", "home_team": "Washington St.",
            "away_team": "Southern Ill.", "status": "scheduled",
        }]
        espn = [
            {"espn_event_id": "e1", "home_team": "Washington State",
             "away_team": "Southern Illinois", "status": "STATUS_IN_PROGRESS"},
            {"espn_event_id": "e2", "home_team": "Duke",
             "away_team": "Harvard", "status": "STATUS_SCHEDULED"},
        ]
        merged, added = merge_schedule_sources(ncaa, espn)
        self.assertEqual(len(merged), 2)
        self.assertEqual(added, 1)
        self.assertEqual(merged[0]["game_id"], "ncaa-1")
        self.assertEqual(merged[1]["game_id"], "espn:e2")
        self.assertEqual(merged[1]["home_team"], "Duke")

    def test_live_schedule_enrichment_applies_neutral_site_before_projection(self):
        ncaa = [{
            "game_id": "ncaa-ill-uconn", "home_team": "Illinois",
            "away_team": "UConn", "neutral_site": "", "venue": "",
        }]
        espn = [{
            "espn_event_id": "espn-ill-uconn", "home_team": "UConn",
            "away_team": "Illinois", "neutral_site": True,
            "venue": "United Center", "venue_city": "Chicago",
            "venue_state": "IL", "venue_country": "USA",
        }]
        enriched = enrich_schedule_context(ncaa, espn)
        self.assertEqual(len(enriched), 1)
        self.assertEqual(enriched[0]["game_id"], "ncaa-ill-uconn")
        self.assertIs(enriched[0]["neutral_site"], True)
        self.assertEqual(enriched[0]["venue"], "United Center")

    def test_live_schedule_enrichment_preserves_explicit_false_neutral_status(self):
        ncaa = [{
            "game_id": "ncaa-home", "home_team": "Home",
            "away_team": "Away", "neutral_site": False,
        }]
        espn = [{
            "espn_event_id": "espn-home", "home_team": "Home",
            "away_team": "Away", "neutral_site": False,
            "venue": "Home Arena", "venue_city": "Home City",
        }]
        enriched = enrich_schedule_context(ncaa, espn)
        self.assertIs(enriched[0]["neutral_site"], False)

    def test_refuses_to_supplement_when_pair_match_ratio_is_low(self):
        ncaa = [
            {"game_id": f"n{i}", "home_team": f"Home {i}", "away_team": f"Away {i}"}
            for i in range(10)
        ]
        espn = [
            {"espn_event_id": f"e{i}", "home_team": f"Home {i}", "away_team": f"Away {i}"}
            for i in range(5)
        ] + [
            {"espn_event_id": f"x{i}", "home_team": f"Other {i}", "away_team": f"Team {i}"}
            for i in range(5)
        ]
        self.assertAlmostEqual(schedule_pair_match_ratio(ncaa, espn), 0.5)
        merged, added = merge_schedule_sources(ncaa, espn, require_complete=False)
        self.assertEqual(len(merged), 10)
        self.assertEqual(added, 0)

    def test_supplements_when_sources_agree_on_existing_matchups(self):
        ncaa = [
            {"game_id": f"n{i}", "home_team": f"Home {i}", "away_team": f"Away {i}"}
            for i in range(10)
        ]
        espn = [
            {"espn_event_id": f"e{i}", "home_team": f"Home {i}", "away_team": f"Away {i}"}
            for i in range(10)
        ] + [
            {"espn_event_id": f"x{i}", "home_team": f"Other {i}", "away_team": f"Team {i}"}
            for i in range(2)
        ]
        merged, added = merge_schedule_sources(ncaa, espn, require_complete=False)
        self.assertEqual(len(merged), 12)
        self.assertEqual(added, 2)


if __name__ == "__main__":
    unittest.main()

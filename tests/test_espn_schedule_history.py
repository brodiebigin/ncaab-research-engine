import tempfile
import unittest
from pathlib import Path

from collectors.espn_schedule_history import (
    enrich_schedule_with_espn_venue,
    fetch_historical_espn_schedule,
)


def event(event_id, date, home, away, neutral, venue):
    return {
        "id": event_id,
        "date": date,
        "status": {"type": {"name": "STATUS_FINAL", "detail": "Final"}},
        "competitions": [{
            "neutralSite": neutral,
            "venue": {
                "fullName": venue,
                "id": event_id,
                "address": {"city": "Chicago", "state": "IL", "country": "USA"},
            },
            "competitors": [
                {"homeAway": "home", "team": {"shortDisplayName": home, "id": "1"}, "score": "70"},
                {"homeAway": "away", "team": {"shortDisplayName": away, "id": "2"}, "score": "65"},
            ],
        }],
    }


class ESPNHistoricalVenueTests(unittest.TestCase):
    def test_fetches_missing_dates_caches_and_joins_neutral_site_by_date_and_pair(self):
        schedule = [
            {"game_id": "g1", "date": "12/02/2026", "home_team": "Home U",
             "away_team": "Away U", "status": "final", "neutral_site": ""},
            {"game_id": "g2", "date": "12/02/2026", "home_team": "Other U",
             "away_team": "Visitor U", "status": "final", "home_score": 65, "away_score": 70, "neutral_site": ""},
        ]
        payload = {"events": [
            event("e1", "2026-12-02T23:00:00Z", "Home U", "Away U", True, "United Center"),
            # ESPN orientation may differ; neutral-site is a game property.
            event("e2", "2026-12-03T01:00:00Z", "Visitor U", "Other U", False, "Other Arena"),
        ]}
        calls = []
        def fetcher(year, month, day):
            calls.append((year, month, day))
            return payload

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "espn_schedule_history.csv"
            cached, fetch_summary = fetch_historical_espn_schedule(
                schedule, path, fetcher=fetcher
            )
            self.assertEqual(fetch_summary["covered_dates"], 1)
            self.assertEqual(fetch_summary["dates_fetched"], 1)
            self.assertEqual(len(cached), 2)
            self.assertTrue(path.exists())

            # A complete cached date must not be fetched again.
            cached_again, second_summary = fetch_historical_espn_schedule(
                schedule, path,
                fetcher=lambda *_: self.fail("complete date should be served from cache"),
            )
            self.assertEqual(second_summary["dates_fetched"], 0)

        enriched, summary = enrich_schedule_with_espn_venue(schedule, cached_again)
        self.assertEqual(summary["espn_match_games"], 2)
        self.assertEqual(summary["neutral_site_true"], 1)
        self.assertEqual(summary["neutral_site_false"], 1)
        self.assertEqual(enriched[0]["neutral_site"], True)
        self.assertEqual(enriched[0]["venue"], "United Center")
        self.assertEqual(enriched[1]["neutral_site"], False)
        self.assertEqual(enriched[1]["venue"], "Other Arena")
        self.assertEqual(enriched[1]["home_team"], "Visitor U")
        self.assertEqual(enriched[1]["away_team"], "Other U")
        self.assertEqual(enriched[1]["home_score"], 70)
        self.assertEqual(enriched[1]["away_score"], 65)
        self.assertEqual(summary["reversed_orientation_games"], 1)

    def test_unknown_neutral_site_is_not_coerced_to_false(self):
        schedule = [{
            "game_id": "g1", "date": "12/02/2026", "home_team": "Home U",
            "away_team": "Away U", "status": "final", "neutral_site": "",
        }]
        rows, summary = enrich_schedule_with_espn_venue(schedule, [{
            "date": "2026-12-02", "home_team": "Home U", "away_team": "Away U",
            "neutral_site": None, "venue": "Unknown Arena",
        }])
        self.assertIsNone(rows[0]["neutral_site"])
        self.assertEqual(summary["neutral_site_unknown"], 1)


if __name__ == "__main__":
    unittest.main()

import io
import zipfile
import unittest

import pandas as pd

from collectors.travel_context import (
    build_team_home_venues,
    build_travel_context,
    haversine_km,
    parse_census_gazetteer_zip,
)


class FakeTimezoneFinder:
    def timezone_at(self, *, lat, lng):
        if lng <= -90:
            return "America/Chicago"
        return "America/New_York"


def census_fixture():
    payload = (
        "USPS\tNAME\tALAND\tINTPTLAT\tINTPTLONG\n"
        "NC\tHome City city\t100000\t35.0\t-78.0\n"
        "TX\tAway City city\t200000\t32.0\t-97.0\n"
        "TN\tNeutral City city\t150000\t36.0\t-86.0\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("2024_Gaz_place_national.txt", payload)
    return parse_census_gazetteer_zip(buffer.getvalue())


def schedule_fixture():
    return pd.DataFrame([
        {
            "home_id": 10, "home_venue_id": 101, "venue_id": 101,
            "venue_address_city": "Home City", "venue_address_state": "NC",
            "away_id": 20, "away_venue_id": 202,
        },
        {
            "home_id": 20, "home_venue_id": 202, "venue_id": 202,
            "venue_address_city": "Away City", "venue_address_state": "TX",
            "away_id": 10, "away_venue_id": 101,
        },
        {
            "home_id": 10, "home_venue_id": 101, "venue_id": 999,
            "venue_address_city": "Neutral City", "venue_address_state": "TN",
            "away_id": 20, "away_venue_id": 202,
        },
    ])


class TravelContextTests(unittest.TestCase):
    def test_haversine_returns_great_circle_kilometres(self):
        self.assertAlmostEqual(haversine_km(0, 0, 0, 1), 111.195, places=2)

    def test_census_gazetteer_parses_city_centroids_and_state(self):
        places = census_fixture()
        self.assertEqual(places[("home city", "NC")]["latitude"], 35.0)
        self.assertEqual(places[("away city", "TX")]["longitude"], -97.0)
        self.assertEqual(
            places[("neutral city", "TN")]["source"],
            "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT",
        )

    def test_team_home_venue_lookup_uses_registered_venue_id(self):
        venues = build_team_home_venues(schedule_fixture())
        self.assertEqual(venues["10"]["home_venue_id"], "101")
        self.assertEqual(venues["10"]["city"], "Home City")
        self.assertEqual(venues["20"]["home_venue_id"], "202")
        self.assertEqual(venues["20"]["city"], "Away City")


    def test_team_home_venue_can_be_resolved_from_away_side_metadata(self):
        schedule = pd.DataFrame([
            {
                "home_id": 10, "home_venue_id": 101, "venue_id": 101,
                "venue_address_city": "Home City", "venue_address_state": "NC",
                "away_id": 20, "away_venue_id": 202,
            },
            {
                "home_id": 30, "home_venue_id": 202, "venue_id": 202,
                "venue_address_city": "Away City", "venue_address_state": "TX",
                "away_id": 10, "away_venue_id": 101,
            },
        ])
        venues = build_team_home_venues(schedule)
        self.assertEqual(venues["20"]["home_venue_id"], "202")
        self.assertEqual(venues["20"]["city"], "Away City")

    def test_neutral_site_reports_both_distances_and_body_clock_shift(self):
        game = {
            "game_id": "game-1",
            "date": "12/04/2026",
            "tip_time": "7:00 PM ET",
            "home_team_espn_id": "10",
            "away_team_espn_id": "20",
            "venue_city": "Neutral City",
            "venue_state": "TN",
            "neutral_site": True,
        }
        lookup, meta = build_travel_context(
            [game], schedule_fixture(), census_fixture(), FakeTimezoneFinder()
        )
        row = lookup["game-1"]
        self.assertGreater(row["home_travel_distance_km"], 0)
        self.assertGreater(row["away_travel_distance_km"], 0)
        self.assertEqual(row["home_timezone_shift_hours"], 0.0)
        self.assertEqual(row["away_timezone_shift_hours"], 1.0)
        self.assertTrue(row["venue_local_tip_time"].startswith("2026-12-04T19:00:00"))
        self.assertEqual(row["travel_assessment"], "CITY_CENTROID_DISTANCE_CONTEXT")
        self.assertEqual(row["travel_time_status"], "NOT_AVAILABLE_NO_VERIFIED_ROUTING_DATA")
        self.assertEqual(meta["games_with_both_team_origins"], 1)

    def test_missing_venue_geocode_fails_closed(self):
        game = {
            "game_id": "unknown",
            "date": "12/04/2026",
            "tip_time": "7:00 PM ET",
            "home_team_espn_id": "10",
            "away_team_espn_id": "20",
            "venue_city": "Unmapped Place",
            "venue_state": "ZZ",
        }
        lookup, meta = build_travel_context(
            [game], schedule_fixture(), census_fixture(), FakeTimezoneFinder()
        )
        self.assertEqual(lookup, {})
        self.assertEqual(meta["games_with_both_team_origins"], 0)


if __name__ == "__main__":
    unittest.main()

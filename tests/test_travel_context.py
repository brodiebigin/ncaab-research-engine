import io
import zipfile
import unittest
from pathlib import Path

import pandas as pd

from collectors.travel_context import (
    build_team_home_venues,
    build_travel_context,
    haversine_km,
    load_census_places,
    load_curated_venue_places,
    load_curated_venue_overrides,
    load_team_home_venue_overrides,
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
        "HI\tHonolulu CCD\t250000\t21.3\t-157.8\n"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("2024_Gaz_place_national.txt", payload)
    return parse_census_gazetteer_zip(buffer.getvalue())



def census_zip(filename, payload):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(filename, payload)
    return buffer.getvalue()


class FakeCensusResponse:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        return None


class FakeCensusSession:
    def __init__(self, places_zip, subdivisions_zip):
        self.places_zip = places_zip
        self.subdivisions_zip = subdivisions_zip

    def get(self, url, **kwargs):
        if "place_national" in url:
            return FakeCensusResponse(self.places_zip)
        if "cousubs_national" in url:
            return FakeCensusResponse(self.subdivisions_zip)
        raise AssertionError(f"Unexpected Census URL: {url}")




class FailingSubdivisionSession(FakeCensusSession):
    def get(self, url, **kwargs):
        if "cousubs_national" in url:
            raise RuntimeError("county subdivision feed unavailable")
        return super().get(url, **kwargs)


class FakeTextResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


class FakeTextSession:
    def __init__(self, text):
        self.response = FakeTextResponse(text)

    def get(self, *args, **kwargs):
        return self.response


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


    def test_census_county_subdivisions_fill_town_gaps_without_overriding_places(self):
        place_payload = (
            "USPS\tNAME\tALAND\tINTPTLAT\tINTPTLONG\n"
            "NC\tHome City city\t100000\t35.0\t-78.0\n"
        )
        subdivision_payload = (
            "USPS\tNAME\tALAND\tINTPTLAT\tINTPTLONG\n"
            "CT\tFairfield town\t200000\t41.14\t-73.26\n"
            "RI\tSmithfield town\t300000\t41.90\t-71.53\n"
            "NC\tHome City town\t999999\t34.0\t-79.0\n"
        )
        places = load_census_places(FakeCensusSession(
            census_zip("2024_Gaz_place_national.txt", place_payload),
            census_zip("2024_Gaz_cousubs_national.txt", subdivision_payload),
        ))
        self.assertEqual(places[("fairfield", "CT")]["latitude"], 41.14)
        self.assertEqual(places[("smithfield", "RI")]["longitude"], -71.53)
        self.assertEqual(
            places[("fairfield", "CT")]["source"],
            "US_CENSUS_2024_GAZETTEER_COUNTY_SUBDIVISION_INTERNAL_POINT",
        )
        self.assertEqual(places[("home city", "NC")]["latitude"], 35.0)



    def test_census_places_survive_optional_county_subdivision_outage(self):
        place_payload = (
            "USPS\tNAME\tALAND\tINTPTLAT\tINTPTLONG\n"
            "NC\tHome City city\t100000\t35.0\t-78.0\n"
        )
        places = load_census_places(FailingSubdivisionSession(
            census_zip("2024_Gaz_place_national.txt", place_payload), b""
        ))
        self.assertEqual(places[("home city", "NC")]["latitude"], 35.0)
        self.assertEqual(places["__meta__"]["county_subdivisions_status"], "UNAVAILABLE")

    def test_curated_places_and_exact_venue_overrides_are_parsed(self):
        places_csv = (
            "city,state,country,latitude,longitude,elevation_m,note\n"
            "University Park,PA,US,40.81,-77.86,,Penn State campus\n"
        )
        places = load_curated_venue_places(FakeTextSession(places_csv))
        self.assertEqual(places[("university park", "PA")]["latitude"], 40.81)
        self.assertEqual(places[("university park", "PA")]["source"], "SPORTSDATAVERSE_CURATED_VENUE_PLACE")
        self.assertEqual(places[("university park", "PA")]["geo_note"], "Penn State campus")

        overrides_csv = (
            "venue_id,city,state,country,latitude,longitude,elevation_m,note\n"
            "2014,,,,39.01,-104.88,,Clune Arena\n"
            "1943,Lahaina,,,,,,missing coordinates\n"
        )
        overrides = load_curated_venue_overrides(FakeTextSession(overrides_csv))
        self.assertEqual(overrides["2014"]["latitude"], 39.01)
        self.assertEqual(overrides["2014"]["source"], "SPORTSDATAVERSE_CURATED_EXACT_VENUE")
        self.assertEqual(overrides["2014"]["geo_note"], "Clune Arena")
        self.assertNotIn("1943", overrides)

    def test_exact_venue_pin_overrides_city_centroid(self):
        game = {
            "game_id": "pinned", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team_espn_id": "10", "away_team_espn_id": "20",
            "venue_id": "999", "venue_city": "Neutral City", "venue_state": "TN",
            "neutral_site": True,
        }
        overrides = {
            "999": {
                "latitude": 36.5, "longitude": -86.5,
                "source": "SPORTSDATAVERSE_CURATED_EXACT_VENUE",
                "matched_place": "Exact Arena",
                "geo_note": "Exact arena pin",
            },
            "101": {
                "latitude": 35.1, "longitude": -78.1,
                "source": "SPORTSDATAVERSE_CURATED_EXACT_VENUE",
                "matched_place": "Home Arena",
            },
        }
        lookup, _ = build_travel_context(
            [game], schedule_fixture(), census_fixture(), FakeTimezoneFinder(), overrides
        )
        self.assertEqual(lookup["pinned"]["venue_geo_source"], "SPORTSDATAVERSE_CURATED_EXACT_VENUE")
        self.assertEqual(lookup["pinned"]["venue_geo_place"], "Exact Arena")
        self.assertEqual(lookup["pinned"]["venue_geo_note"], "Exact arena pin")
        self.assertEqual(lookup["pinned"]["home_origin_geo_source"], "SPORTSDATAVERSE_CURATED_EXACT_VENUE")

    def test_team_home_venue_lookup_uses_registered_venue_id(self):
        venues = build_team_home_venues(schedule_fixture())
        self.assertEqual(venues["10"]["home_venue_id"], "101")
        self.assertEqual(venues["10"]["city"], "Home City")
        self.assertEqual(venues["20"]["home_venue_id"], "202")
        self.assertEqual(venues["20"]["city"], "Away City")


    def test_team_home_venue_lookup_uses_away_side_home_venue_id(self):
        schedule = schedule_fixture()
        schedule.loc[len(schedule)] = {
            "home_id": 10, "home_venue_id": 101, "venue_id": 303,
            "venue_address_city": "Away City", "venue_address_state": "TX",
            "away_id": 30, "away_venue_id": 303,
        }
        venues = build_team_home_venues(schedule)
        self.assertEqual(venues["30"]["home_venue_id"], "303")
        self.assertEqual(venues["30"]["city"], "Away City")


    def test_home_venue_id_is_retained_when_schedule_has_no_venue_city(self):
        schedule = schedule_fixture()
        schedule.loc[len(schedule)] = {
            "home_id": 30, "home_venue_id": 303, "venue_id": 999,
            "venue_address_city": "Neutral City", "venue_address_state": "TN",
            "away_id": 20, "away_venue_id": 202,
        }
        venues = build_team_home_venues(schedule)
        self.assertIn("30", venues)
        self.assertEqual(venues["30"]["home_venue_id"], "303")
        self.assertIsNone(venues["30"]["city"])
        self.assertEqual(venues["30"]["location_status"], "VENUE_ID_ONLY_UNLOCATED")

    def test_exact_venue_pin_resolves_origin_without_city_metadata(self):
        schedule = schedule_fixture()
        schedule.loc[len(schedule)] = {
            "home_id": 30, "home_venue_id": 303, "venue_id": 999,
            "venue_address_city": "Neutral City", "venue_address_state": "TN",
            "away_id": 20, "away_venue_id": 202,
        }
        game = {
            "game_id": "origin-pin",
            "date": "12/04/2026",
            "tip_time": "7:00 PM ET",
            "home_team_espn_id": "30",
            "away_team_espn_id": "20",
            "venue_id": "999",
            "venue_city": "Neutral City",
            "venue_state": "TN",
            "neutral_site": True,
        }
        overrides = {
            "303": {
                "latitude": 36.2, "longitude": -85.4,
                "source": "SPORTSDATAVERSE_CURATED_EXACT_VENUE",
                "matched_place": "Exact Home Arena",
                "geo_note": "Verified venue coordinate",
            }
        }
        lookup, meta = build_travel_context(
            [game], schedule, census_fixture(), FakeTimezoneFinder(), overrides
        )
        row = lookup["origin-pin"]
        self.assertGreater(row["home_travel_distance_km"], 0)
        self.assertEqual(row["home_origin_venue_id"], "303")
        self.assertEqual(row["home_origin_location_status"], "GEO_POINT_RESOLVED")
        self.assertEqual(row["home_origin_geo_source"], "SPORTSDATAVERSE_CURATED_EXACT_VENUE")
        self.assertEqual(meta["team_home_venue_ids_known"], 3)
        self.assertEqual(meta["team_home_venues_matched"], 2)


    def test_manual_team_home_override_loads_with_provenance(self):
        import tempfile
        from pathlib import Path

        payload = (
            "team_espn_id,team_name,home_venue_id,home_venue_name,city,state,latitude,longitude,geo_source,source_url,source_note\n"
            "2634,Tennessee State,2113,Gentry Complex,Nashville,TN,36.1691,-86.8294,MANUAL_CURATED_TEAM_HOME_VENUE_POINT,https://example.org/map,Verified building point\n"
            "62,Hawai'i,540,Bankoh Arena at Stan Sheriff Center,Honolulu,HI,,,MANUAL_CURATED_TEAM_HOME_VENUE_CITY_STATE,https://example.org/hawaii,Official home venue city\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_home_venue_overrides.csv"
            path.write_text(payload, encoding="utf-8")
            overrides = load_team_home_venue_overrides(path)
        self.assertEqual(overrides["2634"]["home_venue_id"], "2113")
        self.assertEqual(overrides["2634"]["home_venue_name"], "Gentry Complex")
        self.assertEqual(overrides["2634"]["city"], "Nashville")
        self.assertEqual(overrides["2634"]["source"], "MANUAL_CURATED_TEAM_HOME_VENUE_POINT")
        self.assertIn("https://example.org/map", overrides["2634"]["geo_note"])
        self.assertEqual(overrides["62"]["home_venue_id"], "540")
        self.assertIsNone(overrides["62"]["latitude"])
        self.assertIsNone(overrides["62"]["longitude"])

    def test_manual_team_home_override_resolves_schedule_geocode_failure(self):
        game = {
            "game_id": "manual-origin", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team_espn_id": "2634", "away_team_espn_id": "20",
            "venue_city": "Neutral City", "venue_state": "TN", "neutral_site": True,
        }
        manual = {
            "2634": {
                "home_venue_id": "manual:2634", "home_venue_name": "Gentry Complex",
                "city": "Nashville", "state": "TN", "latitude": 36.1691,
                "longitude": -86.8294, "source": "MANUAL_CURATED_TEAM_HOME_VENUE_POINT",
                "geo_note": "Verified point and source URL",
            }
        }
        schedule = schedule_fixture()
        schedule.loc[len(schedule)] = {
            "home_id": 2634, "home_venue_id": 2113, "venue_id": 2113,
            "venue_address_city": "Nashville-Davidson", "venue_address_state": "TN",
            "away_id": 20, "away_venue_id": 202,
        }
        lookup, _ = build_travel_context(
            [game], schedule, census_fixture(), FakeTimezoneFinder(),
            team_home_overrides=manual,
        )
        row = lookup["manual-origin"]
        self.assertGreater(row["home_travel_distance_km"], 0)
        self.assertEqual(row["home_origin_venue_id"], "2113")
        self.assertEqual(row["home_origin_city"], "Nashville")
        self.assertEqual(row["home_origin_venue_name"], "Gentry Complex")
        self.assertEqual(row["home_origin_venue_name"], "Gentry Complex")
        self.assertEqual(row["home_origin_geo_source"], "MANUAL_CURATED_TEAM_HOME_VENUE_POINT")
        self.assertEqual(row["home_origin_location_status"], "GEO_POINT_RESOLVED")


    def test_hawaii_city_state_override_uses_census_subdivision_point(self):
        game = {
            "game_id": "hawaii-origin", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team_espn_id": "62", "away_team_espn_id": "20",
            "venue_city": "Neutral City", "venue_state": "TN", "neutral_site": True,
        }
        schedule = pd.DataFrame([
            {
                "home_id": 62, "home_venue_id": 540, "venue_id": 540,
                "venue_address_city": None, "venue_address_state": None,
                "away_id": 20, "away_venue_id": 202,
            },
            {
                "home_id": 20, "home_venue_id": 202, "venue_id": 202,
                "venue_address_city": "Away City", "venue_address_state": "TX",
                "away_id": 62, "away_venue_id": 540,
            },
        ])
        manual = load_team_home_venue_overrides(
            Path(__file__).resolve().parents[1] / "data" / "team_home_venue_overrides.csv"
        )
        lookup, _ = build_travel_context(
            [game], schedule, census_fixture(), FakeTimezoneFinder(),
            team_home_overrides=manual,
        )
        row = lookup["hawaii-origin"]
        self.assertEqual(row["home_origin_venue_id"], "540")
        self.assertEqual(row["home_origin_venue_name"], "Bankoh Arena at Stan Sheriff Center")
        self.assertEqual(row["home_origin_city"], "Honolulu")
        self.assertEqual(row["home_origin_geo_source"], "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT")
        self.assertEqual(row["home_origin_location_status"], "GEO_POINT_RESOLVED")
        self.assertGreater(row["home_travel_distance_km"], 0)


    def test_city_state_only_manual_override_resolves_via_census_geography(self):
        import tempfile
        from pathlib import Path

        payload = (
            "team_espn_id,team_name,home_venue_id,home_venue_name,city,state,latitude,longitude,geo_source,source_url,source_note\n"
            "62,Hawai'i,540,Bankoh Arena at Stan Sheriff Center,Honolulu,HI,,,MANUAL_CURATED_TEAM_HOME_VENUE_CITY_STATE,https://hawaiiathletics.com/sports/2008/5/14/stan_sheriff_center.aspx,Official home venue city only\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "team_home_venue_overrides.csv"
            path.write_text(payload, encoding="utf-8")
            manual = load_team_home_venue_overrides(path)
        self.assertIsNone(manual["62"]["latitude"])
        self.assertEqual(manual["62"]["home_venue_id"], "540")

        schedule = schedule_fixture()
        schedule.loc[len(schedule)] = {
            "home_id": 62, "home_venue_id": 540, "venue_id": 999,
            "venue_address_city": "Neutral City", "venue_address_state": "TN",
            "away_id": 20, "away_venue_id": 202,
        }
        places = census_fixture()
        places[("honolulu", "HI")] = {
            "latitude": 21.3, "longitude": -157.8,
            "source": "US_CENSUS_2024_GAZETTEER_COUNTY_SUBDIVISION_INTERNAL_POINT",
            "matched_place": "Honolulu",
        }
        game = {
            "game_id": "hawaii-origin", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team_espn_id": "62", "away_team_espn_id": "20",
            "venue_city": "Neutral City", "venue_state": "TN", "neutral_site": True,
        }
        lookup, _ = build_travel_context(
            [game], schedule, places, FakeTimezoneFinder(),
            team_home_overrides=manual,
        )
        row = lookup["hawaii-origin"]
        self.assertGreater(row["home_travel_distance_km"], 0)
        self.assertEqual(row["home_origin_venue_id"], "540")
        self.assertEqual(row["home_origin_venue_name"], "Bankoh Arena at Stan Sheriff Center")
        self.assertEqual(
            row["home_origin_geo_source"],
            "US_CENSUS_2024_GAZETTEER_COUNTY_SUBDIVISION_INTERNAL_POINT",
        )

    def test_manual_team_home_override_does_not_replace_automatic_mapping(self):
        game = {
            "game_id": "automatic-wins", "date": "12/04/2026", "tip_time": "7:00 PM ET",
            "home_team_espn_id": "10", "away_team_espn_id": "20",
            "venue_city": "Neutral City", "venue_state": "TN", "neutral_site": True,
        }
        manual = {
            "10": {
                "home_venue_id": "manual:10", "home_venue_name": "Wrong Manual Venue",
                "city": "Elsewhere", "state": "CA", "latitude": 34.0,
                "longitude": -118.0, "source": "MANUAL_CURATED_TEAM_HOME_VENUE_POINT",
                "geo_note": "Must not override schedule data",
            }
        }
        lookup, _ = build_travel_context(
            [game], schedule_fixture(), census_fixture(), FakeTimezoneFinder(),
            team_home_overrides=manual,
        )
        self.assertEqual(lookup["automatic-wins"]["home_origin_city"], "Home City")
        self.assertEqual(
            lookup["automatic-wins"]["home_origin_geo_source"],
            "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT",
        )


    def test_non_d1_home_venue_city_fallbacks_resolve_from_sourced_records(self):
        manual = load_team_home_venue_overrides()
        expected = {
            "2299": ("Hawkins", "TX", "E.W. Rand Center / Anthony Robinson Varsity Gym"),
            "2685": ("Waverly", "IA", "Levick Arena"),
            "2042": ("Rock Island", "IL", "Roy J. Carver P.E. Center"),
        }
        for team_id, (city, state, venue_name) in expected.items():
            self.assertEqual(manual[team_id]["city"], city)
            self.assertEqual(manual[team_id]["state"], state)
            self.assertEqual(manual[team_id]["home_venue_name"], venue_name)
            self.assertIsNone(manual[team_id]["latitude"])
            self.assertIsNone(manual[team_id]["longitude"])

        places = census_fixture()
        places[("hawkins", "TX")] = {
            "latitude": 32.58, "longitude": -95.20,
            "source": "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT",
            "matched_place": "Hawkins",
        }
        places[("waverly", "IA")] = {
            "latitude": 42.73, "longitude": -92.48,
            "source": "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT",
            "matched_place": "Waverly",
        }
        places[("rock island", "IL")] = {
            "latitude": 41.51, "longitude": -90.58,
            "source": "US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT",
            "matched_place": "Rock Island",
        }
        games = []
        for game_id, team_id in (("jarvis", "2299"), ("wartburg", "2685"), ("augustana", "2042")):
            games.append({
                "game_id": game_id, "date": "12/04/2026", "tip_time": "7:00 PM ET",
                "home_team_espn_id": "10", "away_team_espn_id": team_id,
                "venue_id": "999", "venue_city": "Neutral City", "venue_state": "TN",
                "neutral_site": True,
            })
        lookup, _ = build_travel_context(
            games, schedule_fixture(), places, FakeTimezoneFinder(),
            team_home_overrides=manual,
        )
        for game_id, (_, _, venue_name) in (
            ("jarvis", expected["2299"]),
            ("wartburg", expected["2685"]),
            ("augustana", expected["2042"]),
        ):
            row = lookup[game_id]
            self.assertGreater(row["away_travel_distance_km"], 0)
            self.assertEqual(row["away_origin_venue_name"], venue_name)
            self.assertEqual(row["away_origin_location_status"], "GEO_POINT_RESOLVED")
            self.assertIn("US_CENSUS_2024_GAZETTEER", row["away_origin_geo_source"])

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
        self.assertEqual(row["travel_assessment"], "VERIFIED_GEO_POINT_DISTANCE_CONTEXT")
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

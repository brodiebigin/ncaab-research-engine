import json
import tempfile
import unittest
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from collectors.espn_player_box import (
    LICENSE, _parse_release_timestamp, build_player_profiles, build_team_four_factors, fetch_player_profiles, fetch_team_four_factors, load_team_four_factors_cache, load_profile_cache,
    validate_player_box, validate_player_profiles, validate_team_box,
)


def small_box():
    rows = []
    for game_id, game_date in (("g1", "2026-12-01"), ("g2", "2026-12-02")):
        for player_id in range(1, 6):
            primary = player_id == 1
            rows.append({
                "game_id": game_id, "season": 2027, "game_date": game_date,
                "athlete_id": player_id, "athlete_display_name": f"Player {player_id}",
                "team_id": 100, "team_name": "Example University",
                "minutes": 40.0,
                "field_goals_made": 5 if primary else 2,
                "field_goals_attempted": 10 if primary else 5,
                "three_point_field_goals_made": 2 if primary else 1,
                "three_point_field_goals_attempted": 4 if primary else 2,
                "free_throws_made": 4 if primary else 2,
                "free_throws_attempted": 4 if primary else 2,
                "rebounds": 5, "assists": 4 if primary else 1,
                "steals": 1, "blocks": 0, "turnovers": 2 if primary else 1,
                "points": 16 if primary else 7,
                "starter": True, "did_not_play": False,
            })
        rows.append({
            "game_id": game_id, "season": 2027, "game_date": game_date,
            "athlete_id": 99, "athlete_display_name": "DNP Player",
            "team_id": 100, "team_name": "Example University",
            "minutes": 0.0, "field_goals_made": 0, "field_goals_attempted": 0,
            "three_point_field_goals_made": 0, "three_point_field_goals_attempted": 0,
            "free_throws_made": 0, "free_throws_attempted": 0, "rebounds": 0,
            "assists": 0, "steals": 0, "blocks": 0, "turnovers": 0,
            "points": 0, "starter": False, "did_not_play": True,
        })
    return pd.DataFrame(rows)


def small_team_box():
    return pd.DataFrame([
        {"game_id": game_id, "season": 2027, "team_id": 100,
         "field_goals_attempted": 30, "free_throws_attempted": 20,
         "total_turnovers": 10}
        for game_id in ("g1", "g2")
    ])


def large_box():
    rows = []
    for team_index in range(100):
        for player_index in range(5):
            athlete_id = team_index * 5 + player_index + 1
            rows.append({
                "game_id": f"game-{team_index}", "season": 2027,
                "game_date": "2026-12-02", "athlete_id": athlete_id,
                "athlete_display_name": f"Player {athlete_id}",
                "team_id": team_index + 1, "team_name": f"Team {team_index}",
                "minutes": 40.0, "field_goals_made": 2,
                "field_goals_attempted": 5, "three_point_field_goals_made": 1,
                "three_point_field_goals_attempted": 2, "free_throws_made": 2,
                "free_throws_attempted": 2, "rebounds": 4, "assists": 2,
                "steals": 1, "blocks": 0, "turnovers": 1, "points": 7,
                "starter": player_index < 5, "did_not_play": False,
            })
    return pd.DataFrame(rows)


def large_team_box():
    return pd.DataFrame([{
        "game_id": f"game-{team_index}", "season": 2027,
        "team_id": team_index + 1, "field_goals_attempted": 25,
        "free_throws_attempted": 10, "total_turnovers": 10,
    } for team_index in range(100)])


def large_completed_team_box():
    rows = []
    for team_index in range(100):
        home_id, away_id = team_index + 1, team_index + 101
        game_id = f"game-{team_index}"
        rows.extend([
            {
                "game_id": game_id, "season": 2027, "team_id": home_id,
                "opponent_team_id": away_id, "field_goals_attempted": 25,
                "free_throws_attempted": 10, "total_turnovers": 10,
                "team_score": 70, "opponent_team_score": 65, "team_winner": True,
            },
            {
                "game_id": game_id, "season": 2027, "team_id": away_id,
                "opponent_team_id": home_id, "field_goals_attempted": 23,
                "free_throws_attempted": 8, "total_turnovers": 11,
                "team_score": 65, "opponent_team_score": 70, "team_winner": False,
            },
        ])
    return pd.DataFrame(rows)


class ESPNPlayerBoxTests(unittest.TestCase):
    def test_aggregates_minutes_share_usage_and_recent_role_context(self):
        clean = validate_player_box(
            small_box(), 2027, minimum_rows=1, minimum_players=5, minimum_teams=1
        )
        team_box = validate_team_box(small_team_box(), 2027, minimum_rows=1, minimum_teams=1)
        profiles = validate_player_profiles(
            build_player_profiles(clean, team_box), 2027, minimum_rows=5
        )
        star = profiles.loc[profiles["player_id"].eq("1")].iloc[0]
        self.assertEqual(star["games"], 2)
        self.assertEqual(star["starts"], 2)
        self.assertEqual(star["avg_minutes"], 40.0)
        self.assertEqual(star["min_pct"], 20.0)
        self.assertAlmostEqual(star["usage"], 28.2, places=1)
        self.assertEqual(star["usage_quality"], "VALID")
        self.assertAlmostEqual(star["uses_per40"], 13.76, places=2)
        self.assertEqual(star["usage_method"], "BOX_SCORE_ESTIMATE_TEAM_TOTALS")
        self.assertEqual(star["recent_5g_games"], 2)
        self.assertEqual(star["recent_5g_avg_minutes"], 40.0)
        self.assertEqual(star["e_fg"], 60.0)
        self.assertIsNone(star["bpm"])
        self.assertFalse(profiles["player_id"].eq("99").any())

    def test_withholds_out_of_range_usage_but_keeps_per40_role_context(self):
        frame = small_box()
        frame.loc[frame["athlete_id"].eq(1), "field_goals_attempted"] = 60
        clean = validate_player_box(
            frame, 2027, minimum_rows=1, minimum_players=5, minimum_teams=1
        )
        team_box = validate_team_box(small_team_box(), 2027, minimum_rows=1, minimum_teams=1)
        profiles = validate_player_profiles(
            build_player_profiles(clean, team_box), 2027, minimum_rows=5
        )
        star = profiles.loc[profiles["player_id"].eq("1")].iloc[0]
        self.assertTrue(pd.isna(star["usage"]))
        self.assertGreater(star["usage_raw"], 100)
        self.assertEqual(star["usage_quality"], "OUT_OF_RANGE")
        self.assertEqual(star["uses_per40"], 63.76)

    def test_rejects_wrong_season_missing_schema_and_duplicate_player_game(self):
        frame = small_box()
        with self.assertRaisesRegex(ValueError, "season mismatch"):
            validate_player_box(frame.assign(season=2026), 2027, 1, 1, 1)
        with self.assertRaisesRegex(ValueError, "missing fields"):
            validate_player_box(frame.drop(columns=["team_id"]), 2027, 1, 1, 1)
        duplicate = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicate game/player"):
            validate_player_box(duplicate, 2027, 1, 1, 1)

    def test_team_box_validates_unique_team_games_and_turnover_fallback(self):
        clean = validate_team_box(small_team_box(), 2027, minimum_rows=1, minimum_teams=1)
        self.assertAlmostEqual(clean.iloc[0]["team_uses"], 48.8, places=2)
        with self.assertRaisesRegex(ValueError, "season mismatch"):
            validate_team_box(small_team_box().assign(season=2026), 2027, 1, 1)
        duplicate = pd.concat([small_team_box(), small_team_box().iloc[[0]]], ignore_index=True)
        with self.assertRaisesRegex(ValueError, "duplicate game/team"):
            validate_team_box(duplicate, 2027, 1, 1)
        missing_turnovers = small_team_box().copy()
        missing_turnovers["total_turnovers"] = pd.NA
        with self.assertRaisesRegex(ValueError, "coverage is unexpectedly small"):
            validate_team_box(missing_turnovers, 2027, minimum_rows=1, minimum_teams=1)
        fallback = small_team_box().drop(columns=["total_turnovers"])
        fallback["turnovers"] = 8
        fallback["team_turnovers"] = 2
        fallback_clean = validate_team_box(fallback, 2027, minimum_rows=1, minimum_teams=1)
        self.assertAlmostEqual(fallback_clean.iloc[0]["team_uses"], 48.8, places=2)
        player_rows = validate_player_box(
            small_box(), 2027, minimum_rows=1, minimum_players=5, minimum_teams=1
        )
        partial_team_box = validate_team_box(
            small_team_box().iloc[[0]], 2027, minimum_rows=1, minimum_teams=1
        )
        with self.assertRaisesRegex(ValueError, "coverage below 95 percent"):
            build_player_profiles(player_rows, partial_team_box)

    def test_builds_as_of_four_factors_from_paired_team_boxes(self):
        rows = []
        for game_id, game_time in (
            ("g1", "2026-12-01T19:00:00.123456-05:00"),
            ("g2", "2026-12-02T19:00:00-05:00"),
            ("g3", "2026-12-04T10:00:00Z"),
        ):
            rows.extend([
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 100, "team_name": "Alpha", "opponent_team_id": 200,
                    "team_score": 80, "opponent_team_score": 70,
                    "team_winner": game_id != "g3",
                    "field_goals_made": 20, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 8, "free_throws_attempted": 10,
                    "offensive_rebounds": 8, "defensive_rebounds": 20,
                    "total_turnovers": 10,
                },
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 200, "team_name": "Beta", "opponent_team_id": 100,
                    "team_score": 70, "opponent_team_score": 80,
                    "team_winner": False,
                    "field_goals_made": 15, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 4, "free_throws_attempted": 8,
                    "offensive_rebounds": 6, "defensive_rebounds": 18,
                    "total_turnovers": 12,
                },
            ])
        factors = build_team_four_factors(
            pd.DataFrame(rows), 2027,
            as_of=datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc),
            minimum_games=2,
        )
        alpha = factors.loc[factors["team"].eq("Alpha")].iloc[0]
        self.assertEqual(alpha["games_played"], 2)
        self.assertAlmostEqual(alpha["efg_pct"], 60.0, places=2)
        self.assertAlmostEqual(alpha["efg_pct_def"], 42.5, places=2)
        self.assertAlmostEqual(alpha["or_pct"], 30.77, places=2)
        self.assertAlmostEqual(alpha["dr_pct"], 76.92, places=2)
        self.assertAlmostEqual(alpha["ftr"], .25, places=3)
        self.assertEqual(alpha["source"], "ESPN_TEAM_BOX_SPORTSDAVERSE")

    def test_historical_four_factors_exclude_same_day_games_without_completion_timestamp(self):
        rows = []
        for game_id, game_time in (
            ("prior-day", "2026-12-02T20:00:00Z"),
            # This game starts at 3 PM ET and may finish after the target's 6 PM tip.
            ("same-day-overlap", "2026-12-03T20:00:00Z"),
        ):
            rows.extend([
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 100, "team_name": "Alpha", "opponent_team_id": 200,
                    "team_score": 80, "opponent_team_score": 70,
                    "team_winner": True,
                    "field_goals_made": 20, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 8, "free_throws_attempted": 10,
                    "offensive_rebounds": 8, "defensive_rebounds": 20,
                    "total_turnovers": 10,
                },
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 200, "team_name": "Beta", "opponent_team_id": 100,
                    "team_score": 70, "opponent_team_score": 80,
                    "team_winner": False,
                    "field_goals_made": 15, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 4, "free_throws_attempted": 8,
                    "offensive_rebounds": 6, "defensive_rebounds": 18,
                    "total_turnovers": 12,
                },
            ])
        frame = pd.DataFrame(rows)
        tip = datetime(2026, 12, 3, 23, 0, tzinfo=timezone.utc)
        permissive = build_team_four_factors(
            frame, 2027, as_of=tip, minimum_games=1,
        )
        strict = build_team_four_factors(
            frame, 2027, as_of=tip, minimum_games=1,
            exclude_same_eastern_day=True,
        )
        self.assertEqual(
            int(permissive.loc[permissive["team"].eq("Alpha"), "games_played"].iloc[0]),
            2,
        )
        self.assertEqual(
            int(strict.loc[strict["team"].eq("Alpha"), "games_played"].iloc[0]),
            1,
        )

    def test_fetches_fresh_parquet_asset_and_records_license_and_source_time(self):
        frame = large_box()
        buffer = BytesIO()
        frame.to_parquet(buffer, index=False)
        now = datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        player_release = {"assets": [{
            "name": "player_box_2027.parquet",
            "updated_at": "2026-12-03T08:46:48Z",
            "browser_download_url": "https://example.test/player_box_2027.parquet",
        }]}
        team_buffer = BytesIO()
        large_team_box().to_parquet(team_buffer, index=False)
        team_release = {"assets": [{
            "name": "team_box_2027.parquet",
            "updated_at": "2026-12-03T08:46:02Z",
            "browser_download_url": "https://example.test/team_box_2027.parquet",
        }]}

        class PlayerResponse:
            content = buffer.getvalue()
            def raise_for_status(self):
                return None
        class TeamResponse:
            content = team_buffer.getvalue()
            def raise_for_status(self):
                return None

        with patch(
            "collectors.espn_player_box.SESSION.get",
            side_effect=[
                type("TimestampResponse", (), {"text": "2026-12-03 03:46:48 EST", "raise_for_status": lambda self: None})(),
                type("TimestampResponse", (), {"text": "2026-12-03 03:46:02 EST", "raise_for_status": lambda self: None})(),
                PlayerResponse(), TeamResponse(),
            ],
        ), patch("collectors.espn_player_box.get_json", side_effect=AssertionError("release API must not be called")):
            profiles, meta = fetch_player_profiles(2027, now=now, max_age_hours=48)
        self.assertEqual(len(profiles), 500)
        self.assertEqual(meta["license"], LICENSE)
        self.assertEqual(meta["source_rows"], 500)
        self.assertEqual(meta["team_box_source_rows"], 100)
        self.assertEqual(meta["team_box_match_rate"], 1.0)
        self.assertEqual(meta["profile_rows"], 500)
        self.assertEqual(meta["usage_quality_counts"]["LOW_SAMPLE"], 500)
        self.assertTrue(profiles["usage"].isna().all())
        self.assertEqual(meta["source_updated_at_utc"], "2026-12-03T08:46:02+00:00")

    def test_optional_return_includes_validated_player_game_logs(self):
        frame = large_box()
        buffer = BytesIO()
        frame.to_parquet(buffer, index=False)
        now = datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        player_release = {"assets": [{
            "name": "player_box_2027.parquet",
            "updated_at": "2026-12-03T08:46:48Z",
            "browser_download_url": "https://example.test/player_box_2027.parquet",
        }]}
        team_buffer = BytesIO()
        large_completed_team_box().to_parquet(team_buffer, index=False)
        team_release = {"assets": [{
            "name": "team_box_2027.parquet",
            "updated_at": "2026-12-03T08:46:02Z",
            "browser_download_url": "https://example.test/team_box_2027.parquet",
        }]}

        class PlayerResponse:
            content = buffer.getvalue()
            def raise_for_status(self):
                return None
        class TeamResponse:
            content = team_buffer.getvalue()
            def raise_for_status(self):
                return None

        with patch(
            "collectors.espn_player_box.SESSION.get",
            side_effect=[
                type("TimestampResponse", (), {"text": "2026-12-03 03:46:48 EST", "raise_for_status": lambda self: None})(),
                type("TimestampResponse", (), {"text": "2026-12-03 03:46:02 EST", "raise_for_status": lambda self: None})(),
                PlayerResponse(), TeamResponse(),
            ],
        ), patch("collectors.espn_player_box.get_json", side_effect=AssertionError("release API must not be called")):
            profiles, meta, game_logs = fetch_player_profiles(
                2027, now=now, max_age_hours=48, return_game_logs=True
            )
        self.assertEqual(len(profiles), 500)
        self.assertEqual(len(game_logs), 500)
        self.assertEqual(meta["completed_player_game_log_status"], "VERIFIED_COMPLETED_TEAM_BOX_PAIRS")
        self.assertTrue({"game_id", "game_date", "athlete_id", "team_id", "minutes"}.issubset(game_logs.columns))
        self.assertEqual(meta["profile_interpretation"], "SEASON_ROLE_CONTEXT_ONLY_NOT_EXPECTED_MINUTES_OR_INJURY_IMPACT")

    def test_team_four_factor_cache_reuses_fresh_same_season_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta_path, cache_path = root / "meta.json", root / "factors.csv"
            frame = pd.DataFrame([{
                "team": "Alpha", "games_played": 5,
                "efg_pct": 52.0, "efg_pct_def": 49.0,
                "to_pct": 16.0, "to_pct_def": 18.0,
                "or_pct": 31.0, "dr_pct": 69.0,
                "ftr": .30, "ftr_def": .28,
                "source": "ESPN_TEAM_BOX_SPORTSDAVERSE",
            }])
            frame.to_csv(cache_path, index=False)
            meta_path.write_text(json.dumps({
                "season": 2027,
                "source_updated_at_utc": "2026-12-04T11:00:00+00:00",
                "release_tag": "espn_mens_college_basketball_team_boxscores",
                "paired_team_games": 100,
                "minimum_games": 2,
            }), encoding="utf-8")
            loaded, meta = load_team_four_factors_cache(
                meta_path, cache_path, 2027,
                now=datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc),
                max_age_hours=48, minimum_rows=1,
            )
            self.assertEqual(loaded.iloc[0]["team"], "Alpha")
            self.assertEqual(meta["cache_age_hours"], 3.0)
            with self.assertRaisesRegex(ValueError, "different season"):
                load_team_four_factors_cache(
                    meta_path, cache_path, 2026,
                    now=datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc),
                )
            with self.assertRaisesRegex(ValueError, "stale or future-dated"):
                load_team_four_factors_cache(
                    meta_path, cache_path, 2027,
                    now=datetime(2026, 12, 7, 14, 0, tzinfo=timezone.utc),
                    max_age_hours=48,
                )

    def test_parses_est_edt_and_explicit_utc_release_timestamps(self):
        est = _parse_release_timestamp("2026-12-04 06:31:22 EST")
        edt = _parse_release_timestamp("2026-07-04 06:31:22 EDT")
        explicit_utc = _parse_release_timestamp("2026-12-04T11:31:22Z")
        self.assertEqual(est.isoformat(), "2026-12-04T11:31:22+00:00")
        self.assertEqual(edt.isoformat(), "2026-07-04T10:31:22+00:00")
        self.assertEqual(explicit_utc.isoformat(), "2026-12-04T11:31:22+00:00")

    def test_fetch_team_four_factors_uses_fresh_release_asset(self):
        rows = []
        for index in range(30):
            game_id = f"factor-game-{index}"
            game_time = f"2026-12-{1 + index % 3:02d}T{12 + index // 3:02d}:00:00Z"
            rows.extend([
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 100, "team_name": "Alpha", "opponent_team_id": 200,
                    "team_score": 80, "opponent_team_score": 70,
                    "team_winner": True,
                    "field_goals_made": 20, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 8, "free_throws_attempted": 10,
                    "offensive_rebounds": 8, "defensive_rebounds": 20,
                    "total_turnovers": 10,
                },
                {
                    "game_id": game_id, "season": 2027, "game_date_time": game_time,
                    "team_id": 200, "team_name": "Beta", "opponent_team_id": 100,
                    "team_score": 70, "opponent_team_score": 80,
                    "team_winner": False,
                    "field_goals_made": 15, "field_goals_attempted": 40,
                    "three_point_field_goals_made": 4, "free_throws_attempted": 8,
                    "offensive_rebounds": 6, "defensive_rebounds": 18,
                    "total_turnovers": 12,
                },
            ])
        buffer = BytesIO()
        pd.DataFrame(rows).to_parquet(buffer, index=False)
        now = datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc)
        release = {"assets": [{
            "name": "team_box_2027.parquet",
            "updated_at": "2026-12-04T11:31:22Z",
            "browser_download_url": "https://example.test/team_box_2027.parquet",
        }]}

        class TimestampResponse:
            text = "2026-12-04 06:31:22 EST"
            def raise_for_status(self):
                return None

        class AssetResponse:
            content = buffer.getvalue()
            def raise_for_status(self):
                return None

        with patch(
            "collectors.espn_player_box.SESSION.get",
            side_effect=[TimestampResponse(), AssetResponse()],
        ) as download:
            factors, meta = fetch_team_four_factors(2027, now=now, minimum_games=2)
        self.assertIn("/timestamp.txt", download.call_args_list[0].args[0])
        self.assertTrue(download.call_args_list[1].args[0].endswith("/team_box_2027.parquet"))
        self.assertEqual(set(factors["team"]), {"Alpha", "Beta"})
        self.assertEqual(meta["license"], LICENSE)
        self.assertEqual(meta["minimum_games"], 2)
        self.assertEqual(meta["paired_team_games"], 30)
        self.assertLess(meta["freshness_age_hours"], 4.0)
        self.assertEqual(meta["source_updated_at_utc"], "2026-12-04T11:31:22+00:00")

    def test_rejects_stale_team_release_timestamp_before_asset_download(self):
        now = datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc)

        class TimestampResponse:
            text = "2026-12-01T00:00:00Z"
            def raise_for_status(self):
                return None

        with patch(
            "collectors.espn_player_box.SESSION.get",
            return_value=TimestampResponse(),
        ) as download:
            with self.assertRaisesRegex(ValueError, "stale or future-dated"):
                fetch_team_four_factors(2027, now=now, max_age_hours=48)
        self.assertEqual(download.call_count, 1)

    def test_rejects_stale_release_asset_before_download(self):
        now = datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        player_release = {"assets": [{
            "name": "player_box_2027.parquet",
            "updated_at": "2026-12-03T08:46:48Z",
            "browser_download_url": "https://example.test/player_box_2027.parquet",
        }]}
        team_release = {"assets": [{
            "name": "team_box_2027.parquet",
            "updated_at": "2026-12-01T00:00:00Z",
            "browser_download_url": "https://example.test/team_box_2027.parquet",
        }]}
        with patch("collectors.espn_player_box.get_json", side_effect=[player_release, team_release]), patch(
            "collectors.espn_player_box.SESSION.get"
        ) as download:
            with self.assertRaisesRegex(ValueError, "stale or future-dated"):
                fetch_player_profiles(2027, now=now, max_age_hours=48)
        download.assert_not_called()

    def test_profile_cache_marks_older_than_24_hours_stale_and_rejects_wrong_season(self):
        profiles = build_player_profiles(
            validate_player_box(large_box(), 2027), validate_team_box(large_team_box(), 2027)
        )
        now = datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            meta_path, cache_path = Path(tmp) / "meta.json", Path(tmp) / "profiles.csv"
            cache_path.write_text(profiles.to_csv(index=False), encoding="utf-8")
            meta_path.write_text(json.dumps({
                "season": 2027,
                "source_updated_at_utc": "2026-12-02T20:00:00+00:00",
            }), encoding="utf-8")
            loaded, status, _, _ = load_profile_cache(meta_path, cache_path, 2027, now)
            self.assertEqual(len(loaded), 500)
            self.assertEqual(status, "STALE_CACHE")
            wrong_season, wrong_status, _, _ = load_profile_cache(meta_path, cache_path, 2026, now)
            self.assertTrue(wrong_season.empty)
            self.assertEqual(wrong_status, "ERROR")

    def test_loads_only_same_season_profile_cache_and_preserves_source_timestamp(self):
        profiles = build_player_profiles(
            validate_player_box(large_box(), 2027), validate_team_box(large_team_box(), 2027)
        )
        now = datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            meta_path, cache_path = Path(tmp) / "meta.json", Path(tmp) / "profiles.csv"
            cache_path.write_text(profiles.to_csv(index=False), encoding="utf-8")
            meta_path.write_text(json.dumps({
                "season": 2027,
                "source_updated_at_utc": "2026-12-03T08:46:48+00:00",
            }), encoding="utf-8")
            loaded, status, detail, fetched_at = load_profile_cache(
                meta_path, cache_path, 2027, now
            )
        self.assertEqual(len(loaded), 500)
        self.assertEqual(status, "ESPN_CACHED")
        self.assertEqual(fetched_at, "2026-12-03T08:46:48+00:00")


if __name__ == "__main__":
    unittest.main()

"""Evidence-first situational research layer; never alters baseline model projections.

This module extracts only facts supported by the schedule/results and availability
feeds already collected. Missing evidence stays explicitly unknown. It is a
research dossier, not an automatic point-adjustment model.
"""
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
import re

from models.projection import _norm_team


def _game_date(row):
    raw = str(row.get("date") or "").strip()
    if not raw:
        return None
    # Parse date-only values directly. Do not truncate ISO datetimes here:
    # their timezone offset determines the correct Eastern-local game date.
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", raw):
        try:
            return datetime.strptime(raw, "%m/%d/%Y").date()
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date()
        except ValueError:
            return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        # Scoreboard/history timestamps can be UTC instants. All game-date
        # comparisons in this research layer use the NCAA's Eastern-local
        # calendar date, not the UTC date (which differs for late tips).
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(ZoneInfo("America/New_York"))
        return parsed.date()
    except (TypeError, ValueError, OverflowError):
        return None


def _tip_bucket(value):
    raw = str(value or "").strip().upper().replace(" ET", "")
    match = re.search(r"(\d{1,2}):(\d{2})\s*(AM|PM)", raw)
    if not match:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            hour = parsed.hour
        except (TypeError, ValueError):
            return "UNKNOWN"
    else:
        hour = int(match.group(1)) % 12 + (12 if match.group(3) == "PM" else 0)
    if hour < 12:
        return "MORNING"
    if hour < 17:
        return "AFTERNOON"
    return "EVENING"



def _eastern_tip_datetime(date_value, tip_time):
    """Parse an Eastern-time scoreboard tip into an aware datetime."""
    played = _game_date({"date": date_value})
    if played is None:
        return None
    raw = str(tip_time or "").strip().upper()
    if raw.endswith(" ET"):
        raw = raw[:-3].strip()
    for fmt in ("%I:%M %p", "%I %p"):
        try:
            clock = datetime.strptime(raw, fmt).time()
            return datetime(
                played.year, played.month, played.day, clock.hour, clock.minute,
                tzinfo=ZoneInfo("America/New_York"),
            )
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(str(tip_time).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(ZoneInfo("America/New_York"))
    except (TypeError, ValueError):
        return None


def _team_local_tip_history(team, target_tip_et, timezone_name, history):
    """Summarize prior results at the current tip's team-home-timezone clock hour."""
    empty = {
        "local_tip_timezone": timezone_name or "",
        "local_tip_time": None,
        "local_tip_bucket": "UNKNOWN",
        "local_tip_history_prior_games": 0,
        "local_tip_history_sample": 0,
        "local_tip_history_record": "NO_VERIFIED_SAMPLE",
        "local_tip_history_avg_margin": None,
        "local_tip_history_status": "HOME_TIMEZONE_UNKNOWN",
    }
    if target_tip_et is None or not timezone_name:
        return empty
    try:
        home_zone = ZoneInfo(str(timezone_name))
    except Exception:
        return empty
    target_local = target_tip_et.astimezone(home_zone)
    target_bucket = _tip_bucket(target_local.isoformat())
    prior_games = []
    key = _norm_team(team)
    for row in history:
        home, away = _norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))
        if key not in (home, away):
            continue
        tip_et = _eastern_tip_datetime(row.get("date"), row.get("tip_time"))
        if tip_et is None or tip_et >= target_tip_et:
            continue
        hs, aws = _score(row, "home_score"), _score(row, "away_score")
        if hs is None or aws is None:
            continue
        status = str(row.get("status", "")).lower()
        if status and not any(x in status for x in ("final", "completed")):
            continue
        is_home = home == key
        team_score, opponent_score = (hs, aws) if is_home else (aws, hs)
        local_tip = tip_et.astimezone(home_zone)
        prior_games.append({
            "bucket": _tip_bucket(local_tip.isoformat()),
            "margin": team_score - opponent_score,
        })
    matching = [g for g in prior_games if g["bucket"] == target_bucket]
    wins = sum(g["margin"] > 0 for g in matching)
    losses = sum(g["margin"] < 0 for g in matching)
    status = (
        "DESCRIPTIVE_SAMPLE" if len(matching) >= 5
        else "LOW_SAMPLE" if matching
        else "NO_VERIFIED_SAMPLE"
    )
    return {
        "local_tip_timezone": str(timezone_name),
        "local_tip_time": target_local.strftime("%I:%M %p").lstrip("0"),
        "local_tip_bucket": target_bucket,
        "local_tip_history_prior_games": len(prior_games),
        "local_tip_history_sample": len(matching),
        "local_tip_history_record": f"{wins}-{losses}" if matching else "NO_VERIFIED_SAMPLE",
        "local_tip_history_avg_margin": (
            round(sum(g["margin"] for g in matching) / len(matching), 2) if matching else None
        ),
        "local_tip_history_status": status,
    }


def _score(row, key):
    try:
        return float(row.get(key))
    except (TypeError, ValueError):
        return None


def _team_history(team, target_date, bucket, history):
    key = _norm_team(team)
    games = []
    for row in history:
        home, away = _norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))
        if key not in (home, away):
            continue
        played = _game_date(row)
        hs, aws = _score(row, "home_score"), _score(row, "away_score")
        if played is None or played >= target_date or hs is None or aws is None:
            continue
        status = str(row.get("status", "")).lower()
        if status and not any(x in status for x in ("final", "completed")):
            continue
        is_home = home == key
        team_score, opp_score = (hs, aws) if is_home else (aws, hs)
        games.append({
            "date": played,
            "margin": team_score - opp_score,
            "opponent": row.get("away_team") if is_home else row.get("home_team"),
            "bucket": _tip_bucket(row.get("tip_time")),
        })
    games.sort(key=lambda x: x["date"])
    previous = games[-1] if games else None
    bucket_games = [g for g in games if g["bucket"] == bucket]
    wins = sum(g["margin"] > 0 for g in bucket_games)
    losses = sum(g["margin"] < 0 for g in bucket_games)
    return {
        "prior_games_in_archive": len(games),
        "previous_game_date": previous["date"].isoformat() if previous else "",
        # Count full calendar days off between game dates: a next-day game is 0 rest days.
        "rest_days": max(0, (target_date - previous["date"]).days - 1) if previous else None,
        "tip_bucket_sample": len(bucket_games),
        "tip_bucket_record": f"{wins}-{losses}" if bucket_games else "NO_VERIFIED_SAMPLE",
        "tip_bucket_avg_margin": round(sum(g["margin"] for g in bucket_games) / len(bucket_games), 2) if bucket_games else None,
    }



def _comparable_opponent_summary(team, target_opponent, target_date, history, ratings_lookup):
    """Summarize prior results against opponents with a similar Torvik style profile."""
    target = ratings_lookup.get(_norm_team(target_opponent), {}) if ratings_lookup else {}
    try:
        target_profile = [float(target[k]) for k in ("adjoe", "adjde", "adjt")]
    except (TypeError, ValueError, KeyError):
        return {"count": 0, "record": "RATINGS_UNAVAILABLE", "avg_margin": None, "opponents": ""}
    key = _norm_team(team)
    matches = []
    for row in history:
        home, away = _norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))
        if key not in (home, away):
            continue
        played = _game_date(row)
        hs, aws = _score(row, "home_score"), _score(row, "away_score")
        if played is None or played >= target_date or hs is None or aws is None:
            continue
        status = str(row.get("status", "")).lower()
        if status and not any(x in status for x in ("final", "completed")):
            continue
        is_home = home == key
        opponent_name = row.get("away_team") if is_home else row.get("home_team")
        opponent = ratings_lookup.get(_norm_team(opponent_name), {}) if ratings_lookup else {}
        try:
            profile = [float(opponent[k]) for k in ("adjoe", "adjde", "adjt")]
        except (TypeError, ValueError, KeyError):
            continue
        distance = sum(((x-y)/scale)**2 for x, y, scale in zip(profile, target_profile, (5.0, 5.0, 4.0))) ** 0.5
        if distance > 1.75:
            continue
        margin = (hs-aws) if is_home else (aws-hs)
        matches.append((distance, str(opponent_name), margin))
    matches.sort(key=lambda item: item[0])
    if not matches:
        return {"count": 0, "record": "NO_SIMILAR_OPPONENTS_IN_ARCHIVE", "avg_margin": None, "opponents": ""}
    wins = sum(margin > 0 for _, _, margin in matches)
    losses = sum(margin < 0 for _, _, margin in matches)
    ties = sum(margin == 0 for _, _, margin in matches)
    detail = "; ".join(f"{name} ({margin:+.0f}, style distance {distance:.2f})" for distance, name, margin in matches[:5])
    record = f"{wins}-{losses}" + (f"-{ties}" if ties else "")
    return {
        "count": len(matches),
        "record": record,
        "avg_margin": round(sum(item[2] for item in matches)/len(matches), 2),
        "opponents": detail,
    }



def _availability_alert_freshness(alert, target_tip_et, target_date, max_age_hours=48):
    """Fail closed on alerts not tied to the target game and published pre-tip."""
    if target_tip_et is None or target_date is None:
        return None, "TARGET_DATE_OR_TIP_UNKNOWN"
    source_game_date = str(alert.get("source_game_date") or "").strip()
    if source_game_date and source_game_date != target_date.isoformat():
        return None, "SOURCE_GAME_DATE_MISMATCH"
    raw_published = str(alert.get("published_at_utc") or "").strip()
    if not raw_published:
        return None, "PUBLISH_TIME_UNKNOWN"
    try:
        published = datetime.fromisoformat(raw_published.replace("Z", "+00:00"))
        if published.tzinfo is None:
            return None, "PUBLISH_TIME_UNZONED"
        published = published.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None, "PUBLISH_TIME_INVALID"
    age_hours = (
        target_tip_et.astimezone(timezone.utc) - published
    ).total_seconds() / 3600
    if age_hours < 0:
        return age_hours, "PUBLISHED_AFTER_TIP"
    if age_hours > max_age_hours:
        return age_hours, "STALE_OVER_48H"
    return age_hours, (
        "PRETIP_SAME_EVENT_DATE"
        if source_game_date else "PRETIP_WITHIN_48H_NO_EVENT_DATE"
    )

def build_investigative_research(games, schedule_history, availability, ratings_lookup, factors_lookup=None, player_lookup=None, travel_lookup=None):
    """Build a per-game evidence ledger from verified local inputs only."""
    output = []
    history = list(schedule_history or [])
    alerts = list(availability or [])
    for game in games:
        home, away = game.get("home_team", ""), game.get("away_team", "")
        target_date = _game_date(game)
        target_tip_et = _eastern_tip_datetime(game.get("date"), game.get("tip_time"))
        bucket = _tip_bucket(game.get("tip_time"))
        home_history = _team_history(home, target_date, bucket, history) if target_date else {}
        away_history = _team_history(away, target_date, bucket, history) if target_date else {}
        home_comps = _comparable_opponent_summary(home, away, target_date, history, ratings_lookup) if target_date else {"count": 0, "record": "DATE_UNAVAILABLE", "avg_margin": None, "opponents": ""}
        away_comps = _comparable_opponent_summary(away, home, target_date, history, ratings_lookup) if target_date else {"count": 0, "record": "DATE_UNAVAILABLE", "avg_margin": None, "opponents": ""}
        matched_alerts = []
        alert_team_candidates = 0
        excluded_alerts = 0
        alert_ages = []
        game_team_keys = {_norm_team(home), _norm_team(away)}
        for alert in alerts:
            text = " ".join(str(alert.get(k) or "") for k in ("team", "title", "details", "raw_text")).lower()
            alert_team = _norm_team(alert.get("team") or "")
            text_team_match = any(name and name.lower() in text for name in (home, away))
            structured_team_match = bool(alert_team and alert_team in game_team_keys)
            if text_team_match or structured_team_match:
                alert_team_candidates += 1
                age_hours, freshness = _availability_alert_freshness(
                    alert, target_tip_et, target_date
                )
                if not freshness.startswith("PRETIP_"):
                    excluded_alerts += 1
                    continue
                item = dict(alert)
                item["availability_alert_age_hours"] = round(age_hours, 2)
                item["availability_alert_freshness"] = freshness
                alert_ages.append(age_hours)
                player_name = re.sub(r"[^a-z0-9]+", " ", str(alert.get("player") or "").lower()).strip()
                athlete_id = str(alert.get("athlete_id") or "").strip()
                team_id = str(alert.get("team_id") or "").strip()
                profile = None
                match_method = "NO_EXACT_MATCH"
                if athlete_id and team_id:
                    profile = (player_lookup or {}).get(("espn_id", athlete_id, team_id))
                    if profile:
                        match_method = "EXACT_ESPN_ATHLETE_AND_TEAM_ID"
                elif player_name and alert_team:
                    profile = (player_lookup or {}).get((alert_team, player_name))
                    if profile:
                        match_method = "EXACT_NORMALIZED_NAME_AND_TEAM"
                item["player_profile"] = profile or {}
                item["player_profile_match_method"] = match_method
                matched_alerts.append(item)
        h = ratings_lookup.get(_norm_team(home), {}) if ratings_lookup else {}
        a = ratings_lookup.get(_norm_team(away), {}) if ratings_lookup else {}
        hf = factors_lookup.get(_norm_team(home), {}) if factors_lookup else {}
        af = factors_lookup.get(_norm_team(away), {}) if factors_lookup else {}
        profiled_alerts = [x for x in matched_alerts if x.get("player_profile")]
        travel_context = {
            "travel_assessment": "UNKNOWN_NO_VERIFIED_TEAM_AND_VENUE_COORDINATES",
            "travel_distance_basis": "NOT_AVAILABLE",
            "travel_time_status": "NOT_AVAILABLE_NO_VERIFIED_ROUTING_DATA",
            "venue_geo_source": None,
            "venue_geo_place": None,
            "venue_geo_note": None,
            "venue_timezone": None,
            "venue_local_tip_time": None,
            "home_travel_distance_km": None,
            "away_travel_distance_km": None,
            "home_origin_city": None,
            "away_origin_city": None,
            "home_origin_venue_id": None,
            "away_origin_venue_id": None,
            "home_origin_venue_name": None,
            "away_origin_venue_name": None,
            "home_origin_location_status": "NO_REGISTERED_HOME_VENUE_ID",
            "away_origin_location_status": "NO_REGISTERED_HOME_VENUE_ID",
            "home_origin_geo_note": None,
            "away_origin_geo_note": None,
            "home_origin_state": None,
            "away_origin_state": None,
            "home_origin_timezone": None,
            "away_origin_timezone": None,
            "home_origin_geo_source": None,
            "away_origin_geo_source": None,
            "home_timezone_shift_hours": None,
            "away_timezone_shift_hours": None,
            "travel_adjustment": "DESCRIPTIVE_ONLY_NO_MODEL_ADJUSTMENT",
            **(travel_lookup or {}).get(str(game.get("game_id") or ""), {}),
        }
        home_local_tip = _team_local_tip_history(
            home, target_tip_et, travel_context.get("home_origin_timezone"), history
        )
        away_local_tip = _team_local_tip_history(
            away, target_tip_et, travel_context.get("away_origin_timezone"), history
        )
        for prefix, local in (("home", home_local_tip), ("away", away_local_tip)):
            for key, value in local.items():
                travel_context[f"{prefix}_team_{key}"] = value
        travel_context["team_local_tip_time_basis"] = (
            "Eastern scoreboard tip converted to each team's registered home timezone; "
            "historical samples use the same timezone and strict pre-tip cutoff"
        )
        output.append({
            "game_id": game.get("game_id"),
            "date": game.get("date"),
            "tip_time": game.get("tip_time"),
            "tip_bucket": bucket,
            "tip_time_basis": travel_context.get("tip_time_basis", "Eastern-time scoreboard clock; team-home-timezone clock proxy reported separately"),
            "home_team": home,
            "away_team": away,
            "venue": game.get("venue") or "",
            "venue_id": game.get("venue_id"),
            "venue_city": game.get("venue_city") or "",
            "venue_state": game.get("venue_state") or "",
            "venue_country": game.get("venue_country") or "",
            "venue_metadata_source": game.get("venue_metadata_source") or "NOT_AVAILABLE",
            "neutral_site": game.get("neutral_site"),
            **travel_context,
            "home_rest_days_from_archive": home_history.get("rest_days"),
            "away_rest_days_from_archive": away_history.get("rest_days"),
            "home_tip_bucket_record": home_history.get("tip_bucket_record", "NO_VERIFIED_SAMPLE"),
            "home_tip_bucket_sample": home_history.get("tip_bucket_sample", 0),
            "home_tip_bucket_avg_margin": home_history.get("tip_bucket_avg_margin"),
            "away_tip_bucket_record": away_history.get("tip_bucket_record", "NO_VERIFIED_SAMPLE"),
            "away_tip_bucket_sample": away_history.get("tip_bucket_sample", 0),
            "away_tip_bucket_avg_margin": away_history.get("tip_bucket_avg_margin"),
            "availability_alert_count": len(matched_alerts),
            "availability_alert_excluded_count": excluded_alerts,
            "availability_alert_latest_age_hours": round(min(alert_ages), 2) if alert_ages else None,
            "availability_alert_freshness_status": (
                "RECENT_PRETIP_UNVERIFIED"
                if matched_alerts else (
                    "TEAM_ALERTS_EXCLUDED_STALE_OR_UNTIMESTAMPED"
                    if alert_team_candidates else "NO_TEAM_ALERTS_FOUND"
                )
            ),
            "availability_alerts": " | ".join(
                f"{x.get('source_class', x.get('source', 'source'))}: {x.get('title') or x.get('player') or x.get('details')}"
                for x in matched_alerts
            ),
            "availability_alert_player_profile_matches": len(profiled_alerts),
            "availability_alert_player_profiles": " | ".join(
                f"{x.get('player')}: min_share={x['player_profile'].get('min_pct')}, usage_pct={x['player_profile'].get('usage')} [{x['player_profile'].get('usage_quality') or 'TORVIK_ADVANCED'}], uses_per40={x['player_profile'].get('uses_per40')}, avg_minutes={x['player_profile'].get('avg_minutes')}, recent_5g_minutes={x['player_profile'].get('recent_5g_avg_minutes')}, BPM={x['player_profile'].get('bpm')}, games={x['player_profile'].get('games')}"
                for x in profiled_alerts
            ),
            "availability_alert_player_profile_match_methods": " | ".join(
                str(x.get("player_profile_match_method") or "UNKNOWN") for x in profiled_alerts
            ),
            "player_profile_interpretation": "SEASON_ROLE_CONTEXT_ONLY_NOT_EXPECTED_MINUTES_OR_INJURY_IMPACT" if profiled_alerts else "NO_EXACT_PLAYER_PROFILE_MATCH",
            "player_profile_source_status": " | ".join(sorted({str(x["player_profile"].get("_profile_source_status", "UNKNOWN")) for x in profiled_alerts})) if profiled_alerts else "NO_MATCH",
            "player_profile_fetched_at_utc": " | ".join(sorted({str(x["player_profile"].get("_profile_fetched_at_utc", "")) for x in profiled_alerts})) if profiled_alerts else "",
            "home_adj_offense": h.get("adjoe"),
            "home_adj_defense": h.get("adjde"),
            "home_adj_tempo": h.get("adjt"),
            "away_adj_offense": a.get("adjoe"),
            "away_adj_defense": a.get("adjde"),
            "away_adj_tempo": a.get("adjt"),
            "four_factors_source": "Bart Torvik public season Four Factors CSV" if hf and af else "NOT_AVAILABLE",
            "home_off_efg_pct": hf.get("efg_pct"),
            "home_def_efg_pct_allowed": hf.get("efg_pct_def"),
            "home_off_turnover_pct": hf.get("to_pct"),
            "home_def_turnover_pct_forced": hf.get("to_pct_def"),
            "home_off_rebound_pct": hf.get("or_pct"),
            "home_def_rebound_pct": hf.get("dr_pct"),
            "home_off_free_throw_rate": hf.get("ftr"),
            "home_def_free_throw_rate_allowed": hf.get("ftr_def"),
            "home_three_point_attempt_rate": hf.get("fg3_rate"),
            "away_off_efg_pct": af.get("efg_pct"),
            "away_def_efg_pct_allowed": af.get("efg_pct_def"),
            "away_off_turnover_pct": af.get("to_pct"),
            "away_def_turnover_pct_forced": af.get("to_pct_def"),
            "away_off_rebound_pct": af.get("or_pct"),
            "away_def_rebound_pct": af.get("dr_pct"),
            "away_off_free_throw_rate": af.get("ftr"),
            "away_def_free_throw_rate_allowed": af.get("ftr_def"),
            "away_three_point_attempt_rate": af.get("fg3_rate"),
            "four_factors_interpretation": "DESCRIPTIVE_TEAM_SEASON_PROFILE_NOT_MATCHUP_ADJUSTMENT" if hf and af else "UNKNOWN_NO_VERIFIED_TEAM_FACTOR_DATA",
            "home_vs_opponents_similar_to_away_style_count": home_comps["count"],
            "home_vs_similar_style_record": home_comps["record"],
            "home_vs_similar_style_avg_margin": home_comps["avg_margin"],
            "home_comparable_opponent_results": home_comps["opponents"],
            "away_vs_opponents_similar_to_home_style_count": away_comps["count"],
            "away_vs_similar_style_record": away_comps["record"],
            "away_vs_similar_style_avg_margin": away_comps["avg_margin"],
            "away_comparable_opponent_results": away_comps["opponents"],
            "comparable_matchups": "CURRENT_SEASON_ARCHIVE_AND_TEAM_RATINGS; DESCRIPTIVE_ONLY",
            "coaching_tactical_research": "MANUAL_SOURCE_REVIEW_REQUIRED",
            "qualitative_research_status": "PARTIAL_EVIDENCE_ONLY",
            "research_guardrail": "Travel distances are city-centroid proxies, not route times; unknowns remain unknown; no unsupported injury, matchup, or coaching assumptions; no automatic projection adjustment.",
        })
    return output

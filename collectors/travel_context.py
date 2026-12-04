"""Evidence-only travel context using ESPN home-venue metadata and Census city centroids.

Distances are great-circle city-centroid proxies, not road or flight times. This
module never changes projections. Missing or ambiguous locations remain unknown.
"""
from __future__ import annotations

import csv
import io
import math
import re
import unicodedata
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import requests

try:
    from timezonefinder import TimezoneFinder
except ImportError:  # distance context remains usable without timezone polygons
    TimezoneFinder = None

SCHEDULE_URL = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    "espn_mens_college_basketball_schedules/mbb_schedule_{season}.parquet"
)
CENSUS_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    "2024_Gaz_place_national.zip"
)
CENSUS_COSUBS_URL = (
    "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/"
    "2024_Gaz_cousubs_national.zip"
)
CURATED_PLACES_URL = "https://raw.githubusercontent.com/sportsdataverse/sdv-reference-data/main/curated/espn_venue_places.csv"
CURATED_OVERRIDES_URL = "https://raw.githubusercontent.com/sportsdataverse/sdv-reference-data/main/curated/espn_venue_overrides.csv"
USER_AGENT = "NCAABResearchEngine/0.1 (travel context; source: SportsDataverse and US Census)"
STATE_NAMES = {
    "alabama":"AL","alaska":"AK","arizona":"AZ","arkansas":"AR","california":"CA",
    "colorado":"CO","connecticut":"CT","delaware":"DE","district of columbia":"DC",
    "florida":"FL","georgia":"GA","hawaii":"HI","idaho":"ID","illinois":"IL",
    "indiana":"IN","iowa":"IA","kansas":"KS","kentucky":"KY","louisiana":"LA",
    "maine":"ME","maryland":"MD","massachusetts":"MA","michigan":"MI","minnesota":"MN",
    "mississippi":"MS","missouri":"MO","montana":"MT","nebraska":"NE","nevada":"NV",
    "new hampshire":"NH","new jersey":"NJ","new mexico":"NM","new york":"NY",
    "north carolina":"NC","north dakota":"ND","ohio":"OH","oklahoma":"OK","oregon":"OR",
    "pennsylvania":"PA","rhode island":"RI","south carolina":"SC","south dakota":"SD",
    "tennessee":"TN","texas":"TX","utah":"UT","vermont":"VT","virginia":"VA",
    "washington":"WA","west virginia":"WV","wisconsin":"WI","wyoming":"WY",
}
_SUFFIX = re.compile(
    r"\s+(city and borough|consolidated government(?: \(balance\))?|"
    r"municipality|city(?: \(balance\))?|township|town|village|borough|cdp|ccd)$",
    re.IGNORECASE,
)


def normalize_place(value):
    raw = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    raw = raw.replace("&", " and ").replace("-", " ").replace("'", "")
    raw = re.sub(r"[^a-z0-9 ]+", " ", raw)
    return " ".join(raw.split())


def normalize_state(value):
    raw = str(value or "").strip()
    if len(raw) == 2:
        return raw.upper()
    return STATE_NAMES.get(normalize_place(raw), raw.upper())


def canonical_venue_id(value):
    raw = str(value or "").strip()
    if not raw:
        return ""
    try:
        return str(int(float(raw)))
    except (TypeError, ValueError, OverflowError):
        return raw


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dlat = p2 - p1
    dlon = math.radians(float(lon2) - float(lon1))
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1.0, a)))


def parse_census_gazetteer_zip(
    content, source="US_CENSUS_2024_GAZETTEER_CITY_INTERNAL_POINT"
):
    """Return exact (normalized place, state) -> Census internal-point coordinates."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        names = [name for name in archive.namelist() if name.lower().endswith(".txt")]
        if not names:
            raise ValueError("Census Gazetteer ZIP contains no TXT file")
        text = archive.read(names[0]).decode("utf-8", errors="replace")
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    reader.fieldnames = [name.strip() for name in (reader.fieldnames or [])]
    best = {}
    for raw_row in reader:
        row = {str(key).strip(): str(value).strip() if value is not None else "" for key, value in raw_row.items()}
        state = normalize_state(row.get("USPS"))
        name = str(row.get("NAME") or "").strip()
        base = _SUFFIX.sub("", name).strip()
        city_key = normalize_place(base)
        try:
            lat = float(row.get("INTPTLAT"))
            lon = float(row.get("INTPTLONG"))
            land = float(row.get("ALAND") or 0)
        except (TypeError, ValueError):
            continue
        if not city_key or not state or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        key = (city_key, state)
        # When Census has same-name place variants, use the largest land area.
        if key not in best or land > best[key]["land_area"]:
            best[key] = {
                "latitude": lat, "longitude": lon, "land_area": land,
                "source": source,
                "matched_place": name,
            }
    return best


def load_mbb_schedule(season, session=requests):
    response = session.get(
        SCHEDULE_URL.format(season=int(season)),
        headers={"User-Agent": USER_AGENT},
        timeout=120,
    )
    response.raise_for_status()
    frame = pd.read_parquet(io.BytesIO(response.content))
    required = {
        "venue_id", "venue_address_city", "venue_address_state",
        "home_id", "home_venue_id", "away_id", "away_venue_id",
    }
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"SportsDataverse MBB schedule missing required columns: {missing}")
    return frame


def load_census_places(session=requests):
    """Load Census places first, then county subdivisions as an exact-name fallback.

    County subdivisions cover towns in states where the municipality is not a
    Census place. Place records retain priority when the same state/name exists
    in both files.
    """
    response = session.get(CENSUS_URL, headers={"User-Agent": USER_AGENT}, timeout=120)
    response.raise_for_status()
    places = parse_census_gazetteer_zip(response.content)
    try:
        subdivisions_response = session.get(
            CENSUS_COSUBS_URL, headers={"User-Agent": USER_AGENT}, timeout=120
        )
        subdivisions_response.raise_for_status()
        subdivisions = parse_census_gazetteer_zip(
            subdivisions_response.content,
            source="US_CENSUS_2024_GAZETTEER_COUNTY_SUBDIVISION_INTERNAL_POINT",
        )
        for key, point in subdivisions.items():
            places.setdefault(key, point)
        places["__meta__"] = {
            "county_subdivisions_status": "OK",
            "county_subdivisions_places": len(subdivisions),
        }
    except Exception as exc:
        # Preserve the working Places geocoder if the optional town fallback is down.
        places["__meta__"] = {
            "county_subdivisions_status": "UNAVAILABLE",
            "county_subdivisions_places": 0,
            "county_subdivisions_error": str(exc)[:160],
        }
    return places


def load_curated_venue_places(session=requests):
    """Optional curated campus/town and international place points from SportsDataverse."""
    response = session.get(CURATED_PLACES_URL, headers={"User-Agent": USER_AGENT}, timeout=60)
    response.raise_for_status()
    places = {}
    for row in csv.DictReader(io.StringIO(response.text)):
        try:
            lat, lon = float(row["latitude"]), float(row["longitude"])
        except (TypeError, ValueError, KeyError):
            continue
        city = str(row.get("city") or "").strip()
        state = normalize_state(row.get("state"))
        if not city or not state or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        places[(normalize_place(city), state)] = {
            "latitude": lat, "longitude": lon,
            "source": "SPORTSDATAVERSE_CURATED_VENUE_PLACE",
            "matched_place": city,
            "geo_note": str(row.get("note") or "").strip(),
            "country": row.get("country"),
        }
    return places


def load_curated_venue_overrides(session=requests):
    """Optional exact ESPN venue-id pins; incomplete rows are ignored."""
    response = session.get(CURATED_OVERRIDES_URL, headers={"User-Agent": USER_AGENT}, timeout=60)
    response.raise_for_status()
    overrides = {}
    for row in csv.DictReader(io.StringIO(response.text)):
        venue_id = canonical_venue_id(row.get("venue_id"))
        if not venue_id:
            continue
        try:
            lat, lon = float(row.get("latitude")), float(row.get("longitude"))
        except (TypeError, ValueError, KeyError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        overrides[venue_id] = {
            "latitude": lat, "longitude": lon,
            "source": "SPORTSDATAVERSE_CURATED_EXACT_VENUE",
            "matched_place": str(row.get("city") or venue_id),
            "geo_note": str(row.get("note") or "").strip(),
        }
    return overrides



def load_team_home_venue_overrides(path=None):
    """Load manually curated team home venue points or city/state fallbacks."""
    if path is None:
        path = Path(__file__).resolve().parents[1] / "data" / "team_home_venue_overrides.csv"
    path = Path(path)
    if not path.exists():
        return {}
    overrides = {}
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            team_id = canonical_venue_id(row.get("team_espn_id"))
            city = str(row.get("city") or "").strip()
            state = normalize_state(row.get("state"))
            if not team_id or not city or not state:
                continue
            lat_raw = str(row.get("latitude") or "").strip()
            lon_raw = str(row.get("longitude") or "").strip()
            lat = lon = None
            if lat_raw or lon_raw:
                try:
                    lat, lon = float(lat_raw), float(lon_raw)
                except (TypeError, ValueError):
                    continue
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    continue
            source_url = str(row.get("source_url") or "").strip()
            source_note = str(row.get("source_note") or "").strip()
            overrides[team_id] = {
                "home_venue_id": canonical_venue_id(row.get("home_venue_id")) or ("manual:" + team_id),
                "home_venue_name": str(row.get("home_venue_name") or "").strip(),
                "city": city,
                "state": state,
                "latitude": lat,
                "longitude": lon,
                "location_status": "MANUAL_TEAM_HOME_VENUE_OVERRIDE",
                "source": str(row.get("geo_source") or "MANUAL_CURATED_TEAM_HOME_VENUE_CITY_STATE").strip(),
                "geo_note": " ".join(part for part in (source_note, source_url) if part),
            }
    return overrides


def build_team_home_venues(schedule):
    """Map ESPN team IDs to registered home venues using both schedule sides."""
    required = {
        "home_id", "home_venue_id", "away_id", "away_venue_id",
        "venue_id", "venue_address_city", "venue_address_state",
    }
    if not required.issubset(schedule.columns):
        return {}
    venue_locations = {}
    venue_rows = schedule.dropna(subset=["venue_id"]).copy()
    for venue_id, group in venue_rows.groupby("venue_id"):
        cities = group[["venue_address_city", "venue_address_state"]].dropna()
        if cities.empty:
            continue
        counts = cities.astype(str).value_counts()
        city, state = counts.index[0]
        venue_locations[str(int(float(venue_id)))] = {
            "city": city, "state": normalize_state(state),
        }

    home_side = schedule[["home_id", "home_venue_id"]].rename(
        columns={"home_id": "team_id", "home_venue_id": "home_venue_id"}
    )
    away_side = schedule[["away_id", "away_venue_id"]].rename(
        columns={"away_id": "team_id", "away_venue_id": "home_venue_id"}
    )
    teams = pd.concat([home_side, away_side], ignore_index=True).dropna(
        subset=["team_id", "home_venue_id"]
    )
    team_home = {}
    for team_id, group in teams.groupby("team_id"):
        counts = group["home_venue_id"].dropna().astype(str).value_counts()
        if counts.empty:
            continue
        raw_venue_id = counts.index[0]
        try:
            venue_id = str(int(float(raw_venue_id)))
            canonical_team_id = str(int(float(team_id)))
        except (TypeError, ValueError, OverflowError):
            continue
        location = venue_locations.get(venue_id)
        team_home[canonical_team_id] = {
            "home_venue_id": venue_id,
            "city": location.get("city") if location else None,
            "state": location.get("state") if location else None,
            "location_status": (
                "CITY_STATE_MATCHED" if location else "VENUE_ID_ONLY_UNLOCATED"
            ),
            "source": "SPORTSDATAVERSE_MBB_SCHEDULE_HOME_AND_AWAY_VENUE_IDS",
        }
    return team_home


def _tip_datetime_eastern(game):
    date_value = str(game.get("date") or "").strip()
    tip = str(game.get("tip_time") or "").strip().upper().replace(" ET", "")
    if not date_value or not tip:
        return None
    parsed_date = None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            parsed_date = datetime.strptime(date_value[:10], fmt).date()
            break
        except ValueError:
            pass
    if parsed_date is None:
        try:
            parsed_date = datetime.fromisoformat(date_value.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    for fmt in ("%I:%M %p", "%I %p"):
        try:
            clock = datetime.strptime(tip, fmt).time()
            return datetime.combine(parsed_date, clock, tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        except ValueError:
            pass
    return None


def _timezone_name(finder, point):
    if finder is None or not point:
        return None
    try:
        return finder.timezone_at(lat=point["latitude"], lng=point["longitude"])
    except Exception:
        return None


def _offset_hours(zone_name, instant_utc):
    if not zone_name or instant_utc is None:
        return None
    try:
        offset = instant_utc.astimezone(ZoneInfo(zone_name)).utcoffset()
        return round(offset.total_seconds() / 3600, 2) if offset is not None else None
    except Exception:
        return None


def build_travel_context(games, schedule, census_places, timezone_finder=None, venue_overrides=None, team_home_overrides=None):
    """Build provenance-labeled straight-line travel context by canonical game ID.

    Origins use schedule-registered home venues first and explicit manual team
    points only as a fallback. Destinations prefer exact ESPN venue pins, then
    curated/Census place points. No road/flight duration or model adjustment.
    """
    home_venues = build_team_home_venues(schedule)
    for team_id, override in (team_home_overrides or {}).items():
        # Keep schedule data when it resolves to a city/state. A bare registered
        # venue ID is not a usable origin and may be filled by sourced manual data.
        team_id = str(team_id)
        existing = home_venues.get(team_id)
        if not existing or existing.get("location_status") != "CITY_STATE_MATCHED":
            manual = dict(override)
            if existing and existing.get("home_venue_id"):
                # Preserve the actual ESPN-registered home venue ID while filling its missing location.
                manual["home_venue_id"] = existing["home_venue_id"]
            home_venues[team_id] = manual
    lookup = {}
    rows_with_both = 0
    for game in games or []:
        game_id = str(game.get("game_id") or "").strip()
        if not game_id:
            continue
        venue_id = canonical_venue_id(game.get("venue_id"))
        overrides = venue_overrides or {}
        destination = overrides.get(venue_id)
        venue_city = str(game.get("venue_city") or "").strip()
        venue_state = normalize_state(game.get("venue_state"))
        if not destination:
            destination = census_places.get((normalize_place(venue_city), venue_state))
        if not destination:
            continue
        instant_utc = _tip_datetime_eastern(game)
        destination_tz = _timezone_name(timezone_finder, destination)
        venue_local_tip = (
            instant_utc.astimezone(ZoneInfo(destination_tz)).isoformat()
            if instant_utc and destination_tz else None
        )
        result = {
            "travel_assessment": "PARTIAL_UNKNOWN_HOME_ORIGIN",
            "travel_distance_basis": "GREAT_CIRCLE_DISTANCE_BETWEEN_VERIFIED_GEO_POINTS",
            "travel_time_status": "NOT_AVAILABLE_NO_VERIFIED_ROUTING_DATA",
            "venue_geo_source": destination["source"],
            "venue_geo_place": destination.get("matched_place"),
            "venue_geo_note": destination.get("geo_note"),
            "venue_timezone": destination_tz,
            "venue_local_tip_time": venue_local_tip,
            "tip_time_basis": (
                "ESPN_EASTERN_TIP_CONVERTED_TO_VENUE_IANA_TIMEZONE"
                if venue_local_tip else "EASTERN_SCOREBOARD_CLOCK_ONLY"
            ),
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
            "home_timezone_shift_hours": None,
            "away_timezone_shift_hours": None,
            "travel_adjustment": "DESCRIPTIVE_ONLY_NO_MODEL_ADJUSTMENT",
        }
        home_id = str(game.get("home_team_espn_id") or "").strip()
        away_id = str(game.get("away_team_espn_id") or "").strip()
        for side, team_id in (("home", home_id), ("away", away_id)):
            origin = home_venues.get(team_id)
            if not origin:
                continue
            origin_venue_id = origin["home_venue_id"]
            manual_origin = (team_home_overrides or {}).get(str(team_id), {})
            result[f"{side}_origin_venue_id"] = origin_venue_id
            result[f"{side}_origin_venue_name"] = (
                origin.get("home_venue_name") or manual_origin.get("home_venue_name")
            )
            result[f"{side}_origin_city"] = origin.get("city") or manual_origin.get("city")
            result[f"{side}_origin_state"] = origin.get("state") or manual_origin.get("state")
            result[f"{side}_origin_location_status"] = origin.get("location_status", "VENUE_ID_ONLY_UNLOCATED")
            if origin.get("latitude") is not None and origin.get("longitude") is not None:
                origin_point = {
                    "latitude": origin["latitude"],
                    "longitude": origin["longitude"],
                    "source": origin.get("source", "MANUAL_VERIFIED_TEAM_HOME_VENUE_POINT"),
                    "geo_note": origin.get("geo_note"),
                }
            else:
                origin_point = overrides.get(origin_venue_id)
                if not origin_point and origin.get("city") and origin.get("state"):
                    origin_point = census_places.get(
                        (normalize_place(origin["city"]), origin["state"])
                    )
            # A schedule may contain a city/state string that the gazetteer cannot
            # resolve. Only after the automatic exact-ID and city/state paths fail
            # may a sourced manual point or city/state fallback be considered.
            if not origin_point and manual_origin:
                if manual_origin.get("latitude") is not None and manual_origin.get("longitude") is not None:
                    origin_point = {
                        "latitude": manual_origin["latitude"],
                        "longitude": manual_origin["longitude"],
                        "source": manual_origin.get("source", "MANUAL_VERIFIED_TEAM_HOME_VENUE_POINT"),
                        "geo_note": manual_origin.get("geo_note"),
                    }
                elif manual_origin.get("city") and manual_origin.get("state"):
                    manual_city_point = census_places.get(
                        (normalize_place(manual_origin["city"]), manual_origin["state"])
                    )
                    if manual_city_point:
                        origin_point = dict(manual_city_point)
                        origin_point["geo_note"] = manual_origin.get("geo_note")
                if origin_point:
                    result[f"{side}_origin_city"] = manual_origin.get("city") or result[f"{side}_origin_city"]
                    result[f"{side}_origin_state"] = manual_origin.get("state") or result[f"{side}_origin_state"]
                    result[f"{side}_origin_venue_name"] = (
                        manual_origin.get("home_venue_name") or result[f"{side}_origin_venue_name"]
                    )
            if not origin_point:
                result[f"{side}_origin_location_status"] = "VENUE_ID_KNOWN_COORDINATES_UNRESOLVED"
                continue
            result[f"{side}_origin_location_status"] = "GEO_POINT_RESOLVED"
            distance = haversine_km(
                origin_point["latitude"], origin_point["longitude"],
                destination["latitude"], destination["longitude"],
            )
            origin_tz = _timezone_name(timezone_finder, origin_point)
            shift = None
            origin_offset = _offset_hours(origin_tz, instant_utc)
            destination_offset = _offset_hours(destination_tz, instant_utc)
            if origin_offset is not None and destination_offset is not None:
                shift = round(destination_offset - origin_offset, 2)
            result[f"{side}_travel_distance_km"] = round(distance, 1)
            result[f"{side}_origin_city"] = result.get(f"{side}_origin_city") or origin.get("city") or origin_point.get("matched_place")
            result[f"{side}_origin_venue_id"] = origin_venue_id
            result[f"{side}_origin_state"] = result.get(f"{side}_origin_state") or origin.get("state")
            result[f"{side}_origin_timezone"] = origin_tz
            result[f"{side}_origin_geo_source"] = origin_point["source"]
            result[f"{side}_origin_geo_note"] = origin_point.get("geo_note")
            result[f"{side}_timezone_shift_hours"] = shift
        if result["home_travel_distance_km"] is not None and result["away_travel_distance_km"] is not None:
            result["travel_assessment"] = "VERIFIED_GEO_POINT_DISTANCE_CONTEXT"
            rows_with_both += 1
        elif result["home_travel_distance_km"] is not None or result["away_travel_distance_km"] is not None:
            result["travel_assessment"] = "PARTIAL_HOME_OR_AWAY_TRAVEL_CONTEXT"
        lookup[game_id] = result
    return lookup, {
        "games_with_destination_geocode": len(lookup),
        "games_with_both_team_origins": rows_with_both,
        "team_home_venues_matched": sum(
            bool(row.get("city") and row.get("state")) for row in home_venues.values()
        ),
        "team_home_venue_ids_known": len(home_venues),
        "schedule_rows": len(schedule),
        "timezonefinder_available": timezone_finder is not None,
    }


def fetch_travel_context(games, season=None):
    """Fetch the public current-season schedule and Census place centroids, then build travel proxies."""
    from datetime import date as date_type
    current = date_type.today()
    if season is None:
        season = current.year + 1 if current.month >= 7 else current.year
    schedule = load_mbb_schedule(season)
    places = load_census_places()
    try:
        curated_places = load_curated_venue_places()
    except Exception:
        curated_places = {}
    places.update(curated_places)
    try:
        overrides = load_curated_venue_overrides()
    except Exception:
        overrides = {}
    finder = TimezoneFinder(in_memory=True) if TimezoneFinder is not None else None
    geo_source_meta = places.pop("__meta__", {})
    try:
        team_home_overrides = load_team_home_venue_overrides()
    except Exception:
        team_home_overrides = {}
    lookup, meta = build_travel_context(
        games, schedule, places, finder, overrides, team_home_overrides
    )
    meta.update(geo_source_meta)
    meta["manual_team_home_overrides"] = len(team_home_overrides)
    meta["curated_place_points"] = len(curated_places)
    meta["exact_venue_overrides"] = len(overrides)
    return lookup, meta

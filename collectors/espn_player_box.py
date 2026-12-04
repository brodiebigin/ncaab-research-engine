"""Free ESPN MBB player-box fallback via SportsDataverse.

The feed is descriptive season-role context only. It does not provide BPM,
expected minutes, injury impact, or an automatic model adjustment.
"""
from datetime import datetime, timezone
from io import BytesIO
import json
from pathlib import Path

import pandas as pd

from collectors.http import SESSION, get_json

PLAYER_RELEASE_TAG = "espn_mens_college_basketball_player_boxscores"
TEAM_RELEASE_TAG = "espn_mens_college_basketball_team_boxscores"
PLAYER_RELEASE_DOWNLOAD_BASE = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    + PLAYER_RELEASE_TAG
)
TEAM_RELEASE_DOWNLOAD_BASE = (
    "https://github.com/sportsdataverse/sportsdataverse-data/releases/download/"
    + TEAM_RELEASE_TAG
)
LICENSE = "CC BY 4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by/4.0/"
ATTRIBUTION = "hoopR-mbb-data / SportsDataverse; upstream source: ESPN men's college basketball API"
REQUIRED_COLUMNS = {
    "game_id", "season", "game_date", "athlete_id", "athlete_display_name",
    "team_id", "team_name", "minutes", "field_goals_made",
    "field_goals_attempted", "three_point_field_goals_made",
    "three_point_field_goals_attempted", "free_throws_made",
    "free_throws_attempted", "rebounds", "assists", "steals", "blocks",
    "turnovers", "points", "starter", "did_not_play",
}
NUMERIC_COLUMNS = [
    "minutes", "field_goals_made", "field_goals_attempted",
    "three_point_field_goals_made", "three_point_field_goals_attempted",
    "free_throws_made", "free_throws_attempted", "offensive_rebounds",
    "defensive_rebounds", "rebounds", "assists", "steals", "blocks",
    "turnovers", "fouls", "points",
]


def _utc_datetime(value):
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _bool_series(series):
    return series.fillna(False).astype(str).str.strip().str.lower().isin(
        {"true", "1", "yes", "y"}
    )


def validate_player_box(
    frame: pd.DataFrame, season: int, minimum_rows: int = 500,
    minimum_players: int = 300, minimum_teams: int = 100,
) -> pd.DataFrame:
    clean = frame.copy()
    missing = REQUIRED_COLUMNS - set(clean.columns)
    if missing:
        raise ValueError(f"ESPN player-box schema missing fields: {sorted(missing)}")
    clean["season"] = pd.to_numeric(clean["season"], errors="coerce")
    if clean["season"].isna().any() or not clean["season"].eq(int(season)).all():
        raise ValueError(f"ESPN player-box season mismatch; expected {season}")
    for column in NUMERIC_COLUMNS:
        if column in clean:
            clean[column] = pd.to_numeric(clean[column], errors="coerce")
    for column in ("game_id", "athlete_id", "team_id"):
        clean[column] = clean[column].astype("string").str.strip()
    for column in ("athlete_display_name", "team_name"):
        clean[column] = clean[column].fillna("").astype(str).str.strip()
    clean["game_date"] = pd.to_datetime(clean["game_date"], format="mixed", errors="coerce", utc=True)
    clean = clean.dropna(subset=["game_id", "athlete_id", "team_id", "game_date", "minutes"])
    clean = clean[
        clean["game_id"].ne("") & clean["athlete_id"].ne("") & clean["team_id"].ne("")
        & clean["athlete_display_name"].ne("") & clean["team_name"].ne("")
    ].copy()
    if clean["minutes"].lt(0).any() or clean["minutes"].gt(65).any():
        raise ValueError("ESPN player-box minutes outside plausible range")
    if clean.duplicated(["game_id", "athlete_id"]).any():
        raise ValueError("ESPN player-box contains duplicate game/player rows")
    if len(clean) < minimum_rows:
        raise ValueError(f"ESPN player-box incomplete: {len(clean)} rows; expected at least {minimum_rows}")
    if clean["athlete_id"].nunique() < minimum_players or clean["team_id"].nunique() < minimum_teams:
        raise ValueError("ESPN player-box identity coverage is unexpectedly small")
    return clean.reset_index(drop=True)


def validate_team_box(
    frame: pd.DataFrame, season: int, minimum_rows: int = 100, minimum_teams: int = 100,
) -> pd.DataFrame:
    clean = frame.copy()
    required = {"game_id", "season", "team_id", "field_goals_attempted", "free_throws_attempted"}
    missing = required - set(clean.columns)
    if missing:
        raise ValueError(f"ESPN team-box schema missing fields: {sorted(missing)}")
    clean["season"] = pd.to_numeric(clean["season"], errors="coerce")
    if clean["season"].isna().any() or not clean["season"].eq(int(season)).all():
        raise ValueError(f"ESPN team-box season mismatch; expected {season}")
    numeric_team_columns = (
        "field_goals_made", "field_goals_attempted",
        "three_point_field_goals_made", "three_point_field_goals_attempted",
        "free_throws_made", "free_throws_attempted", "offensive_rebounds",
        "defensive_rebounds", "team_score", "opponent_team_score",
        "total_turnovers", "turnovers", "team_turnovers",
    )
    for column in numeric_team_columns:
        if column in clean:
            clean[column] = pd.to_numeric(clean[column], errors="coerce")
    fallback_turnovers = clean["turnovers"].fillna(0.0) if "turnovers" in clean else None
    if fallback_turnovers is not None and "team_turnovers" in clean:
        fallback_turnovers = fallback_turnovers + clean["team_turnovers"].fillna(0.0)
    if "total_turnovers" in clean:
        clean["team_turnovers_for_usage"] = clean["total_turnovers"]
        if fallback_turnovers is not None:
            clean["team_turnovers_for_usage"] = clean["team_turnovers_for_usage"].fillna(fallback_turnovers)
        # Missing turnover totals are unknown, not zero. They are dropped below
        # and must still pass the downstream player/team-game coverage threshold.
    elif fallback_turnovers is not None:
        clean["team_turnovers_for_usage"] = fallback_turnovers
    else:
        raise ValueError("ESPN team-box schema has no usable turnover total")
    for column in ("game_id", "team_id", "opponent_team_id"):
        if column in clean:
            clean[column] = clean[column].astype("string").str.strip()
    if "game_date_time" in clean:
        clean["game_date_time"] = pd.to_datetime(clean["game_date_time"], format="mixed", errors="coerce", utc=True)
    elif "game_date" in clean:
        clean["game_date_time"] = pd.to_datetime(clean["game_date"], errors="coerce", utc=True)
    clean = clean.dropna(subset=[
        "game_id", "team_id", "field_goals_attempted",
        "free_throws_attempted", "team_turnovers_for_usage",
    ])
    clean = clean[clean["game_id"].ne("") & clean["team_id"].ne("")].copy()
    if clean.duplicated(["game_id", "team_id"]).any():
        raise ValueError("ESPN team-box contains duplicate game/team rows")
    if len(clean) < minimum_rows or clean["team_id"].nunique() < minimum_teams:
        raise ValueError("ESPN team-box coverage is unexpectedly small")
    if (
        clean["field_goals_attempted"].lt(0).any()
        or clean["free_throws_attempted"].lt(0).any()
        or clean["team_turnovers_for_usage"].lt(0).any()
    ):
        raise ValueError("ESPN team-box possession inputs contain negative values")
    clean["team_uses"] = (
        clean["field_goals_attempted"]
        + 0.44 * clean["free_throws_attempted"]
        + clean["team_turnovers_for_usage"]
    )
    if clean["team_uses"].le(0).any():
        raise ValueError("ESPN team-box has non-positive team possession inputs")
    return clean.reset_index(drop=True)


def build_team_four_factors(
    frame: pd.DataFrame, season: int, as_of: datetime | None = None,
    minimum_games: int = 2, exclude_same_eastern_day: bool = False,
) -> pd.DataFrame:
    """Derive season-to-date Four Factors from completed ESPN team boxes.

    Only completed, paired team-game rows strictly before the as-of time are
    used. For historical pregame replay, set exclude_same_eastern_day=True:
    ESPN stores game start time, not final-box publication time, so same-day
    completed games may have finished after the target tip. Opponent rows
    supply defensive factors; unpaired opponents are excluded.
    """
    if minimum_games < 1:
        raise ValueError("minimum_games must be positive")
    clean = validate_team_box(frame, season, minimum_rows=1, minimum_teams=2)
    required = {
        "game_date_time", "team_name", "opponent_team_id", "team_score",
        "opponent_team_score", "team_winner", "field_goals_made", "field_goals_attempted",
        "three_point_field_goals_made", "free_throws_attempted",
        "offensive_rebounds", "defensive_rebounds",
    }
    missing = required - set(clean.columns)
    if missing:
        raise ValueError(f"ESPN team-box Four Factors missing fields: {sorted(missing)}")
    current = as_of or datetime.now(timezone.utc)
    current = current.astimezone(timezone.utc) if current.tzinfo else current.replace(tzinfo=timezone.utc)
    clean = clean[
        clean["game_date_time"].notna()
        & clean["game_date_time"].lt(pd.Timestamp(current))
        & clean["team_score"].gt(0)
        & clean["opponent_team_score"].gt(0)
        & clean["team_winner"].notna()
    ].copy()
    if exclude_same_eastern_day:
        as_of_eastern_date = pd.Timestamp(current).tz_convert("America/New_York").date()
        game_eastern_dates = clean["game_date_time"].dt.tz_convert("America/New_York").dt.date
        clean = clean[game_eastern_dates < as_of_eastern_date].copy()
    if clean.empty:
        raise ValueError("No completed ESPN team boxes strictly before the requested as-of time")

    opponent_columns = {
        "team_id": "opponent_team_id",
        "team_score": "opp_team_score",
        "opponent_team_score": "opp_row_opponent_team_score",
        "team_winner": "opp_team_winner",
        "field_goals_made": "opp_fgm",
        "field_goals_attempted": "opp_fga",
        "three_point_field_goals_made": "opp_tpm",
        "free_throws_attempted": "opp_fta",
        "offensive_rebounds": "opp_oreb",
        "defensive_rebounds": "opp_dreb",
        "team_turnovers_for_usage": "opp_turnovers",
    }
    opponent = clean[["game_id", *opponent_columns]].rename(columns=opponent_columns)
    paired = clean.merge(
        opponent, on=["game_id", "opponent_team_id"], how="inner",
        validate="one_to_one",
    )
    # ESPN exposes the final winner flag only after a result is settled.
    # Require reciprocal scores and exactly one winner to prevent live/incomplete
    # box-score rows from leaking into pregame features.
    paired = paired[
        paired["team_score"].eq(paired["opp_row_opponent_team_score"])
        & paired["opponent_team_score"].eq(paired["opp_team_score"])
        & paired["team_winner"].ne(paired["opp_team_winner"])
    ].copy()
    if paired.empty:
        raise ValueError("No verified completed paired opponent team boxes available for Four Factors")
    name_column = next(
        (column for column in ("team_location", "team_display_name", "team_name")
         if column in paired and paired[column].fillna("").astype(str).str.strip().ne("").any()),
        "team_name",
    )
    numeric = [
        "field_goals_made", "field_goals_attempted",
        "three_point_field_goals_made", "free_throws_attempted",
        "offensive_rebounds", "defensive_rebounds", "team_turnovers_for_usage",
        "opp_fgm", "opp_fga", "opp_tpm", "opp_fta", "opp_oreb", "opp_dreb",
        "opp_turnovers",
    ]
    for column in numeric:
        paired[column] = pd.to_numeric(paired[column], errors="coerce")
    paired = paired.dropna(subset=numeric)
    if paired.empty:
        raise ValueError("Paired ESPN team boxes lack complete Four Factors inputs")

    sums = paired.groupby("team_id", sort=False).agg(
        team=(name_column, "first"),
        games_played=("game_id", "nunique"),
        fgm=("field_goals_made", "sum"),
        fga=("field_goals_attempted", "sum"),
        tpm=("three_point_field_goals_made", "sum"),
        fta=("free_throws_attempted", "sum"),
        oreb=("offensive_rebounds", "sum"),
        dreb=("defensive_rebounds", "sum"),
        turnovers=("team_turnovers_for_usage", "sum"),
        opp_fgm=("opp_fgm", "sum"),
        opp_fga=("opp_fga", "sum"),
        opp_tpm=("opp_tpm", "sum"),
        opp_fta=("opp_fta", "sum"),
        opp_oreb=("opp_oreb", "sum"),
        opp_dreb=("opp_dreb", "sum"),
        opp_turnovers=("opp_turnovers", "sum"),
    ).reset_index()
    if sums["team"].astype(str).str.lower().duplicated(keep=False).any() and "team_display_name" in paired:
        display_names = paired.groupby("team_id", sort=False)["team_display_name"].first()
        duplicate_names = sums["team"].astype(str).str.lower().duplicated(keep=False)
        sums.loc[duplicate_names, "team"] = sums.loc[duplicate_names, "team_id"].map(display_names)
    sums = sums[sums["games_played"].ge(minimum_games)].copy()
    sums = sums[
        sums["fga"].gt(0) & sums["opp_fga"].gt(0)
        & (sums["oreb"] + sums["opp_dreb"]).gt(0)
        & (sums["dreb"] + sums["opp_oreb"]).gt(0)
    ].copy()
    if sums.empty:
        raise ValueError("No teams meet the minimum paired-game Four Factors sample")
    sums["efg_pct"] = 100.0 * (sums["fgm"] + 0.5 * sums["tpm"]) / sums["fga"]
    sums["efg_pct_def"] = 100.0 * (sums["opp_fgm"] + 0.5 * sums["opp_tpm"]) / sums["opp_fga"]
    sums["to_pct"] = 100.0 * sums["turnovers"] / (
        sums["fga"] + 0.44 * sums["fta"] + sums["turnovers"]
    )
    sums["to_pct_def"] = 100.0 * sums["opp_turnovers"] / (
        sums["opp_fga"] + 0.44 * sums["opp_fta"] + sums["opp_turnovers"]
    )
    sums["or_pct"] = 100.0 * sums["oreb"] / (sums["oreb"] + sums["opp_dreb"])
    sums["dr_pct"] = 100.0 * sums["dreb"] / (sums["dreb"] + sums["opp_oreb"])
    sums["ftr"] = sums["fta"] / sums["fga"]
    sums["ftr_def"] = sums["opp_fta"] / sums["opp_fga"]
    result = sums[[
        "team", "games_played", "efg_pct", "efg_pct_def", "to_pct",
        "to_pct_def", "or_pct", "dr_pct", "ftr", "ftr_def",
    ]].copy()
    result["source"] = "ESPN_TEAM_BOX_SPORTSDAVERSE"
    return result.reset_index(drop=True)


def _parse_release_timestamp(value: str) -> datetime:
    """Parse SportsDataverse timestamps as Eastern local time or preserve explicit offsets."""
    raw_timestamp = str(value).strip().splitlines()[0].strip()
    if raw_timestamp.upper().endswith((" EST", " EDT")):
        raw_timestamp = raw_timestamp.rsplit(" ", 1)[0].strip()
    parsed_timestamp = pd.to_datetime(raw_timestamp, errors="raise")
    if parsed_timestamp.tzinfo is None:
        parsed_timestamp = parsed_timestamp.tz_localize("America/New_York")
    return parsed_timestamp.tz_convert("UTC").to_pydatetime()


def fetch_team_four_factors(
    season: int, now: datetime | None = None, max_age_hours: float = 48.0,
    minimum_games: int = 2, raw_cache_path: str | Path | None = None,
):
    """Fetch current-season team boxes and derive a fresh, as-of Four Factors table."""
    current = now or datetime.now(timezone.utc)
    current = current.astimezone(timezone.utc) if current.tzinfo else current.replace(tzinfo=timezone.utc)
    # Avoid the unauthenticated GitHub Releases API (60 requests/hour), which
    # can be exhausted by parallel CI runs. SportsDataverse publishes a public
    # timestamp.txt sidecar alongside its release assets.
    timestamp_url = f"{TEAM_RELEASE_DOWNLOAD_BASE}/timestamp.txt"
    timestamp_response = SESSION.get(timestamp_url, timeout=25)
    timestamp_response.raise_for_status()
    timestamp_text = str(getattr(timestamp_response, "text", "")).strip()
    if not timestamp_text:
        raise ValueError("SportsDataverse team-box release timestamp sidecar is empty")
    try:
        updated = _parse_release_timestamp(timestamp_text)
    except Exception as exc:
        raise ValueError(f"Invalid SportsDataverse release timestamp sidecar: {timestamp_text[:80]}") from exc
    age_hours = (current - updated).total_seconds() / 3600.0
    if age_hours < 0 or age_hours > max_age_hours:
        raise ValueError(f"ESPN team-box asset stale or future-dated: {age_hours:.1f} hours")
    asset_name = f"team_box_{int(season)}.parquet"
    url = f"{TEAM_RELEASE_DOWNLOAD_BASE}/{asset_name}"
    response = SESSION.get(url, timeout=60)
    response.raise_for_status()
    if len(response.content) < 1024 or len(response.content) > 100 * 1024 * 1024:
        raise ValueError(f"ESPN team-box asset size outside expected bounds: {len(response.content)} bytes")
    raw = pd.read_parquet(BytesIO(response.content))
    if raw_cache_path is not None:
        raw_path = Path(raw_cache_path)
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        raw.to_csv(raw_path, index=False)
    factors = build_team_four_factors(raw, season, as_of=current, minimum_games=minimum_games)
    meta = {
        "season": int(season),
        "fetched_at_utc": current.isoformat(),
        "source_updated_at_utc": updated.isoformat(),
        "source_url": url,
        "release_timestamp_url": timestamp_url,
        "release_tag": TEAM_RELEASE_TAG,
        "source": "ESPN men's college basketball team-game boxes mirrored by SportsDataverse hoopR-mbb-data",
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION,
        "team_box_source_rows": int(len(raw)),
        "raw_cache_path": str(raw_cache_path) if raw_cache_path is not None else None,
        "paired_team_games": int(len(raw) - raw["game_id"].nunique()) if "game_id" in raw else 0,
        "factor_team_rows": int(len(factors)),
        "minimum_games": int(minimum_games),
        "asset_size_bytes": int(len(response.content)),
        "freshness_age_hours": round(age_hours, 2),
        "as_of_utc": current.isoformat(),
        "interpretation": "UNADJUSTED_SEASON_TO_DATE_BOX_SCORE_FACTORS_WITH_OPPONENT_SPLITS",
    }
    return factors, meta


def load_team_four_factors_cache(
    meta_path: str | Path, cache_path: str | Path, season: int,
    now: datetime | None = None, max_age_hours: float = 48.0,
    minimum_rows: int = 1,
):
    """Load only same-season, source-fresh ESPN team factors from the local cache."""
    meta_file, data_file = Path(meta_path), Path(cache_path)
    if not meta_file.is_file() or not data_file.is_file():
        raise FileNotFoundError("ESPN team Four Factors cache or metadata file is missing")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    if int(meta.get("season", 0)) != int(season):
        raise ValueError("ESPN team Four Factors cache belongs to a different season")
    if meta.get("release_tag") != "espn_mens_college_basketball_team_boxscores":
        raise ValueError("ESPN team Four Factors cache has an unexpected source release")
    if not meta.get("source_updated_at_utc"):
        raise ValueError("ESPN team Four Factors cache is missing its source publication time")
    current = now or datetime.now(timezone.utc)
    current = current.astimezone(timezone.utc) if current.tzinfo else current.replace(tzinfo=timezone.utc)
    updated = _utc_datetime(meta["source_updated_at_utc"])
    age_hours = (current - updated).total_seconds() / 3600.0
    if age_hours < 0 or age_hours > max_age_hours:
        raise ValueError(f"ESPN team Four Factors cache stale or future-dated: {age_hours:.1f} hours")
    frame = pd.read_csv(data_file)
    required = {
        "team", "games_played", "efg_pct", "efg_pct_def", "to_pct",
        "to_pct_def", "or_pct", "dr_pct", "ftr", "ftr_def", "source",
    }
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"ESPN team Four Factors cache missing fields: {sorted(missing)}")
    if len(frame) < minimum_rows:
        raise ValueError(f"ESPN team Four Factors cache has only {len(frame)} rows")
    if not frame["source"].astype(str).str.contains("ESPN", case=False).all():
        raise ValueError("ESPN team Four Factors cache contains a non-ESPN source")
    if frame["team"].astype(str).str.strip().eq("").any():
        raise ValueError("ESPN team Four Factors cache has blank team names")
    numeric = sorted(required - {"team", "source"})
    for column in numeric:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    if frame[numeric].isna().any().any():
        raise ValueError("ESPN team Four Factors cache contains missing numeric values")
    meta["cache_age_hours"] = round(age_hours, 2)
    return frame.reset_index(drop=True), meta


def build_player_profiles(frame: pd.DataFrame, team_box_frame: pd.DataFrame) -> pd.DataFrame:
    """Aggregate ESPN player-game boxes into descriptive current-season profiles."""
    work = frame.copy()
    for column in NUMERIC_COLUMNS:
        if column not in work:
            work[column] = 0.0
        work[column] = pd.to_numeric(work[column], errors="coerce").fillna(0.0)
    work["starter_flag"] = _bool_series(work["starter"])
    work["dnp_flag"] = _bool_series(work["did_not_play"])
    work["active_appearance"] = work["minutes"].gt(0) & ~work["dnp_flag"]
    work["player_uses"] = (
        work["field_goals_attempted"]
        + 0.44 * work["free_throws_attempted"]
        + work["turnovers"]
    )
    team_minutes = (
        work.groupby(["game_id", "team_id"], dropna=False)
        .agg(team_minutes=("minutes", "sum"))
        .reset_index()
    )
    team_box = team_box_frame[["game_id", "team_id", "team_uses"]].copy()
    work = work.merge(team_minutes, on=["game_id", "team_id"], how="left", validate="many_to_one")
    work = work.merge(team_box, on=["game_id", "team_id"], how="left", validate="many_to_one")
    valid_team_game = work["team_uses"].notna() & work["team_minutes"].between(150, 260)
    if valid_team_game.mean() < 0.95:
        raise ValueError("ESPN matched team-box / plausible team-minute coverage below 95 percent")
    work = work[valid_team_game].copy()
    work["usage_numerator"] = work["player_uses"] * (work["team_minutes"] / 5.0)
    work["usage_denominator"] = work["minutes"] * work["team_uses"]

    rows = []
    group_keys = ["athlete_id", "team_id", "athlete_display_name", "team_name", "season"]
    for key, group in work.groupby(group_keys, dropna=False, sort=False):
        athlete_id, team_id, player_name, team_name, season = key
        appearances = group[group["active_appearance"]].copy()
        games = len(appearances)
        if games == 0:
            continue
        totals = {column: float(group[column].sum()) for column in NUMERIC_COLUMNS if column in group}
        team_minutes = float(group["team_minutes"].sum())
        player_minutes = totals.get("minutes", 0.0)
        fga = totals.get("field_goals_attempted", 0.0)
        fgm = totals.get("field_goals_made", 0.0)
        tpa = totals.get("three_point_field_goals_attempted", 0.0)
        tpm = totals.get("three_point_field_goals_made", 0.0)
        fta = totals.get("free_throws_attempted", 0.0)
        points = totals.get("points", 0.0)
        usage_denominator = float(group["usage_denominator"].sum())
        usage_raw = (
            100.0 * float(group["usage_numerator"].sum()) / usage_denominator
            if usage_denominator > 0 else None
        )
        if usage_raw is None:
            usage_quality = "UNAVAILABLE"
        elif usage_raw < 0 or usage_raw > 100:
            usage_quality = "OUT_OF_RANGE"
        elif games < 2 or player_minutes < 40:
            usage_quality = "LOW_SAMPLE"
        else:
            usage_quality = "VALID"
        usage = usage_raw if usage_quality == "VALID" else None
        uses_per40 = (
            40.0 * float(group["player_uses"].sum()) / player_minutes
            if player_minutes > 0 else None
        )
        efg = 100.0 * (fgm + 0.5 * tpm) / fga if fga > 0 else None
        ts_denominator = 2.0 * (fga + 0.44 * fta)
        ts_pct = 100.0 * points / ts_denominator if ts_denominator > 0 else None
        recent = appearances.sort_values("game_date").tail(5)
        recent_minutes = float(recent["minutes"].mean()) if len(recent) else None
        last_game = appearances["game_date"].max()
        starts = int(appearances["starter_flag"].sum())
        rows.append({
            "player_name": player_name,
            "team": team_name,
            "player_id": str(athlete_id),
            "team_id": str(team_id),
            "season": int(season),
            "games": int(games),
            "starts": starts,
            "start_pct": round(100.0 * starts / games, 2),
            "minutes": round(player_minutes, 1),
            "avg_minutes": round(player_minutes / games, 2),
            "recent_5g_avg_minutes": round(recent_minutes, 2) if recent_minutes is not None else None,
            "recent_5g_games": int(len(recent)),
            "min_pct": round(100.0 * player_minutes / team_minutes, 2) if team_minutes > 0 else None,
            "usage": round(usage, 2) if usage is not None else None,
            "usage_raw": round(usage_raw, 2) if usage_raw is not None else None,
            "usage_quality": usage_quality,
            "uses_per40": round(uses_per40, 2) if uses_per40 is not None else None,
            "usage_method": "BOX_SCORE_ESTIMATE_TEAM_TOTALS",
            "o_rtg": None,
            "bpm": None,
            "e_fg": round(efg, 2) if efg is not None else None,
            "ts_pct": round(ts_pct, 2) if ts_pct is not None else None,
            "three_p_pct": round(100.0 * tpm / tpa, 2) if tpa > 0 else None,
            "three_pa_rate": round(tpa / fga, 4) if fga > 0 else None,
            "free_throw_rate": round(fta / fga, 4) if fga > 0 else None,
            "points": round(points, 1),
            "avg_points": round(points / games, 2),
            "avg_rebounds": round(totals.get("rebounds", 0.0) / games, 2),
            "avg_assists": round(totals.get("assists", 0.0) / games, 2),
            "avg_steals": round(totals.get("steals", 0.0) / games, 2),
            "avg_blocks": round(totals.get("blocks", 0.0) / games, 2),
            "avg_turnovers": round(totals.get("turnovers", 0.0) / games, 2),
            "last_game_date": last_game.date().isoformat(),
            "source": "ESPN player box via SportsDataverse hoopR-mbb-data",
        })
    profiles = pd.DataFrame(rows)
    if profiles.empty:
        raise ValueError("ESPN player-box aggregation produced no active player profiles")
    profiles = profiles.sort_values(["team", "player_name"]).reset_index(drop=True)
    return profiles


def validate_player_profiles(frame: pd.DataFrame, season: int, minimum_rows: int = 300) -> pd.DataFrame:
    clean = frame.copy()
    required = {"player_name", "team", "player_id", "team_id", "season", "games", "min_pct", "usage", "uses_per40", "usage_quality"}
    missing = required - set(clean.columns)
    if missing:
        raise ValueError(f"ESPN player-profile cache missing fields: {sorted(missing)}")
    if clean.empty or not pd.to_numeric(clean["season"], errors="coerce").eq(int(season)).all():
        raise ValueError("ESPN player-profile cache has wrong season or is empty")
    if len(clean) < minimum_rows:
        raise ValueError(f"ESPN player-profile cache incomplete: {len(clean)} rows")
    clean["games"] = pd.to_numeric(clean["games"], errors="coerce")
    clean["min_pct"] = pd.to_numeric(clean["min_pct"], errors="coerce")
    clean["usage"] = pd.to_numeric(clean["usage"], errors="coerce")
    clean["uses_per40"] = pd.to_numeric(clean["uses_per40"], errors="coerce")
    if (
        clean["games"].isna().any() or clean["games"].le(0).any()
        or clean["min_pct"].isna().any()
        or clean["player_id"].isna().any() or clean["team_id"].isna().any()
        or clean["player_name"].fillna("").astype(str).str.strip().eq("").any()
        or clean["team"].fillna("").astype(str).str.strip().eq("").any()
        or clean["usage_quality"].isna().any()
    ):
        raise ValueError("ESPN player-profile cache missing valid identity, games, minutes share or usage quality")
    if clean["min_pct"].lt(0).any() or clean["min_pct"].gt(100).any():
        raise ValueError("ESPN player-profile minutes share outside 0-100")
    if clean["uses_per40"].notna().mean() < 0.80 or clean["uses_per40"].dropna().lt(0).any():
        raise ValueError("ESPN player-profile uses-per-40 coverage or values invalid")
    if clean["usage"].dropna().lt(0).any() or clean["usage"].dropna().gt(100).any():
        raise ValueError("ESPN validated usage percentage outside 0-100")
    allowed_quality = {"VALID", "LOW_SAMPLE", "OUT_OF_RANGE", "UNAVAILABLE"}
    if not set(clean["usage_quality"].dropna().astype(str)).issubset(allowed_quality):
        raise ValueError("ESPN player-profile usage quality label invalid")
    if clean.duplicated(["player_id", "team_id"]).any():
        raise ValueError("ESPN player-profile contains duplicate player/team rows")
    return clean.reset_index(drop=True)



def filter_completed_player_game_logs(
    player_frame: pd.DataFrame, team_box_frame: pd.DataFrame
) -> tuple[pd.DataFrame, str]:
    """Keep only player rows whose opponent team boxes prove a completed result."""
    required = {
        "game_id", "team_id", "opponent_team_id", "team_score",
        "opponent_team_score", "team_winner",
    }
    if not required.issubset(team_box_frame.columns):
        return player_frame.iloc[0:0].copy(), "UNAVAILABLE_MISSING_SETTLED_TEAM_BOX_FIELDS"
    teams = team_box_frame[list(required)].copy()
    teams["team_score"] = pd.to_numeric(teams["team_score"], errors="coerce")
    teams["opponent_team_score"] = pd.to_numeric(teams["opponent_team_score"], errors="coerce")
    teams = teams.dropna(subset=list(required))
    teams = teams[
        teams["team_score"].gt(0) & teams["opponent_team_score"].gt(0)
    ].copy()
    opponent = teams.rename(columns={
        "team_id": "opponent_id",
        "team_score": "opponent_row_team_score",
        "opponent_team_score": "opponent_row_opponent_score",
        "team_winner": "opponent_row_winner",
    })
    paired = teams.merge(
        opponent,
        left_on=["game_id", "opponent_team_id"],
        right_on=["game_id", "opponent_id"],
        how="inner",
        validate="one_to_one",
    )
    paired = paired[
        paired["team_score"].eq(paired["opponent_row_opponent_score"])
        & paired["opponent_team_score"].eq(paired["opponent_row_team_score"])
        & paired["team_winner"].ne(paired["opponent_row_winner"])
    ].copy()
    if paired.empty:
        return player_frame.iloc[0:0].copy(), "NO_VERIFIED_COMPLETED_OPPONENT_PAIRS"
    keys = paired[["game_id", "team_id"]].drop_duplicates()
    clean = player_frame.merge(
        keys, on=["game_id", "team_id"], how="inner", validate="many_to_one"
    )
    return clean.reset_index(drop=True), "VERIFIED_COMPLETED_TEAM_BOX_PAIRS"

def fetch_player_profiles(
    season: int, now: datetime | None = None, max_age_hours: float = 48.0,
    return_game_logs: bool = False,
):
    current = now or datetime.now(timezone.utc)
    current = current.astimezone(timezone.utc) if current.tzinfo else current.replace(tzinfo=timezone.utc)
    # Read the public release timestamp sidecars and download the known assets
    # directly. The unauthenticated GitHub Releases API is rate-limited at 60
    # requests/hour and was causing 403s in parallel CI runs.
    player_timestamp_url = f"{PLAYER_RELEASE_DOWNLOAD_BASE}/timestamp.txt"
    team_timestamp_url = f"{TEAM_RELEASE_DOWNLOAD_BASE}/timestamp.txt"
    player_timestamp_response = SESSION.get(player_timestamp_url, timeout=25)
    player_timestamp_response.raise_for_status()
    team_timestamp_response = SESSION.get(team_timestamp_url, timeout=25)
    team_timestamp_response.raise_for_status()
    player_timestamp_text = str(getattr(player_timestamp_response, "text", "")).strip()
    team_timestamp_text = str(getattr(team_timestamp_response, "text", "")).strip()
    if not player_timestamp_text or not team_timestamp_text:
        raise ValueError("SportsDataverse player/team release timestamp sidecar is empty")
    try:
        player_updated = _parse_release_timestamp(player_timestamp_text)
        team_updated = _parse_release_timestamp(team_timestamp_text)
    except Exception as exc:
        raise ValueError("Invalid SportsDataverse player/team release timestamp sidecar") from exc
    player_age_hours = (current - player_updated).total_seconds() / 3600.0
    team_age_hours = (current - team_updated).total_seconds() / 3600.0
    if player_age_hours < 0 or player_age_hours > max_age_hours:
        raise ValueError(f"ESPN player-box asset stale or future-dated: {player_age_hours:.1f} hours")
    if team_age_hours < 0 or team_age_hours > max_age_hours:
        raise ValueError(f"ESPN team-box asset stale or future-dated: {team_age_hours:.1f} hours")
    player_asset_name = f"player_box_{int(season)}.parquet"
    team_asset_name = f"team_box_{int(season)}.parquet"
    player_url = f"{PLAYER_RELEASE_DOWNLOAD_BASE}/{player_asset_name}"
    team_url = f"{TEAM_RELEASE_DOWNLOAD_BASE}/{team_asset_name}"
    player_response = SESSION.get(player_url, timeout=60)
    player_response.raise_for_status()
    team_response = SESSION.get(team_url, timeout=60)
    team_response.raise_for_status()
    for label, payload in (("player-box", player_response.content), ("team-box", team_response.content)):
        if len(payload) < 1024 or len(payload) > 100 * 1024 * 1024:
            raise ValueError(f"ESPN {label} asset size outside expected bounds: {len(payload)} bytes")
    clean = validate_player_box(pd.read_parquet(BytesIO(player_response.content)), season)
    team_box = validate_team_box(pd.read_parquet(BytesIO(team_response.content)), season)
    team_game_keys = clean[["game_id", "team_id"]].drop_duplicates()
    matched_team_games = team_game_keys.merge(
        team_box[["game_id", "team_id"]].drop_duplicates(),
        on=["game_id", "team_id"], how="inner",
    )
    team_box_match_rate = len(matched_team_games) / max(1, len(team_game_keys))
    profiles = validate_player_profiles(build_player_profiles(clean, team_box), season)
    completed_game_logs, game_log_status = filter_completed_player_game_logs(clean, team_box)
    usage_quality_counts = {
        str(key): int(value) for key, value in profiles["usage_quality"].value_counts(dropna=False).items()
    }
    meta = {
        "season": int(season),
        "fetched_at_utc": current.isoformat(),
        "source_updated_at_utc": min(player_updated, team_updated).isoformat(),
        "source_url": player_url,
        "team_box_source_url": team_url,
        "release_tag": PLAYER_RELEASE_TAG,
        "team_box_release_tag": TEAM_RELEASE_TAG,
        "release_timestamp_url": player_timestamp_url,
        "team_box_release_timestamp_url": team_timestamp_url,
        "release_tag": PLAYER_RELEASE_TAG,
        "team_box_release_tag": TEAM_RELEASE_TAG,
        "source": "ESPN men's college basketball player and team box scores mirrored by SportsDataverse hoopR-mbb-data",
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "attribution": ATTRIBUTION,
        "source_rows": int(len(clean)),
        "profile_rows": int(len(profiles)),
        "usage_quality_counts": usage_quality_counts,
        "player_box_asset_size_bytes": int(len(player_response.content)),
        "team_box_asset_size_bytes": int(len(team_response.content)),
        "asset_updated_at_utc": player_updated.isoformat(),
        "team_box_asset_updated_at_utc": team_updated.isoformat(),
        "team_box_source_rows": int(len(team_box)),
        "team_box_match_rate": round(team_box_match_rate, 4),
        "player_box_freshness_age_hours": round(player_age_hours, 2),
        "team_box_freshness_age_hours": round(team_age_hours, 2),
        "freshness_age_hours": round(max(player_age_hours, team_age_hours), 2),
        "profile_interpretation": "SEASON_ROLE_CONTEXT_ONLY_NOT_EXPECTED_MINUTES_OR_INJURY_IMPACT",
        "completed_player_game_log_status": game_log_status,
        "completed_player_game_log_rows": int(len(completed_game_logs)),
        "completed_player_game_log_games": int(completed_game_logs["game_id"].nunique()),
    }
    if return_game_logs:
        return profiles, meta, completed_game_logs.copy()
    return profiles, meta


def load_profile_cache(meta_path, cache_path, season: int, now: datetime, max_age_hours: float = 168.0):
    if not meta_path.exists() or not cache_path.exists():
        return pd.DataFrame(), "ERROR", "ESPN player profile cache unavailable", None
    try:
        import json
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if int(meta.get("season", 0)) != int(season):
            raise ValueError("wrong season")
        updated = _utc_datetime(meta["source_updated_at_utc"])
        current = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
        age_hours = (current - updated).total_seconds() / 3600.0
        if age_hours < 0 or age_hours > max_age_hours:
            raise ValueError("source asset future-dated or older than cache limit")
        profiles = validate_player_profiles(pd.read_csv(cache_path), season)
        status = "ESPN_CACHED" if age_hours <= 24 else "STALE_CACHE"
        detail = f"validated CC BY 4.0 ESPN profile cache aged {age_hours:.1f} hours."
        return profiles, status, detail, updated.isoformat()
    except Exception as exc:
        return pd.DataFrame(), "ERROR", f"ESPN profile cache invalid: {str(exc)[:120]}", None

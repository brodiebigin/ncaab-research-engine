"""Append-only, timestamped adjusted-rating snapshots for leakage-safe research."""
from pathlib import Path

import pandas as pd

from models.projection import _norm_team


IDENTITY_COLUMNS = {"season", "team", "observed_at_utc"}


def append_ratings_snapshot(
    path: Path, season: int, observed_at_utc: str, ratings: pd.DataFrame
) -> pd.DataFrame:
    """Persist one validated ratings export with its actual source observation time."""
    if ratings is None or ratings.empty:
        return pd.DataFrame()
    observed = pd.to_datetime(observed_at_utc, utc=True, errors="coerce")
    if pd.isna(observed):
        raise ValueError("A valid ratings source observation timestamp is required")
    if "team" not in ratings.columns:
        raise ValueError("Ratings snapshot requires a team column")

    snapshot = ratings.copy()
    snapshot["team"] = snapshot["team"].astype(str).str.strip()
    snapshot = snapshot[snapshot["team"].ne("") & snapshot["team"].ne("nan")].copy()
    snapshot["_team_key"] = snapshot["team"].map(_norm_team)
    if snapshot["_team_key"].eq("").any() or snapshot["_team_key"].duplicated().any():
        raise ValueError("Ratings snapshot contains blank or duplicate normalized team names")
    snapshot["season"] = int(season)
    snapshot["observed_at_utc"] = observed.isoformat()
    snapshot = snapshot.drop(columns=["_team_key"])

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = pd.read_csv(path)
        combined = pd.concat([previous, snapshot], ignore_index=True, sort=False)
    else:
        combined = snapshot
    if not IDENTITY_COLUMNS.issubset(combined.columns):
        raise ValueError("Ratings history is missing snapshot identity fields")

    combined["_team_key"] = combined["team"].map(_norm_team)
    combined["_observed"] = pd.to_datetime(
        combined["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    combined = combined.dropna(subset=["_observed"])
    combined = combined.drop_duplicates(
        subset=["season", "_team_key", "_observed"], keep="last"
    )
    combined = combined.sort_values(
        ["season", "_observed", "_team_key"], kind="stable"
    ).drop(columns=["_team_key", "_observed"])
    combined.to_csv(path, index=False)
    return combined


def select_ratings_snapshot_asof(
    history: pd.DataFrame, team: str, season: int, tip_time_utc: str
) -> dict | None:
    """Return the latest team ratings row strictly before tip, never a future snapshot."""
    if history is None or history.empty:
        return None
    tip = pd.to_datetime(tip_time_utc, utc=True, errors="coerce")
    if pd.isna(tip):
        raise ValueError("A valid game tip timestamp is required")
    if not IDENTITY_COLUMNS.issubset(history.columns):
        raise ValueError("Ratings history is missing snapshot identity fields")
    key = _norm_team(team)
    candidates = history.copy()
    candidates["_team_key"] = candidates["team"].map(_norm_team)
    candidates["_observed"] = pd.to_datetime(
        candidates["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    candidates = candidates[
        pd.to_numeric(candidates["season"], errors="coerce").eq(int(season))
        & candidates["_team_key"].eq(key)
        & candidates["_observed"].notna()
        & candidates["_observed"].lt(tip)
    ]
    if candidates.empty:
        return None
    row = candidates.sort_values("_observed", kind="stable").iloc[-1]
    return row.drop(labels=["_team_key", "_observed"]).to_dict()

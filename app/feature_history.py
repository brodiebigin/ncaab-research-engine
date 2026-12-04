"""Append-only, timestamped team-feature snapshots for leakage-safe model research."""
from pathlib import Path

import pandas as pd


def append_team_factor_snapshot(
    path: Path,
    season: int,
    observed_at_utc: str,
    factors: pd.DataFrame,
) -> pd.DataFrame:
    """Persist a team-season factor export with its true observation timestamp.

    Cached exports retain their original fetched timestamp. The timestamp is never
    replaced with the current run time, so downstream walk-forward joins can require
    a feature snapshot strictly before each game's scheduled tip.
    """
    if factors is None or factors.empty:
        return pd.DataFrame()

    observed = pd.to_datetime(observed_at_utc, utc=True, errors="coerce")
    if pd.isna(observed):
        raise ValueError("A valid source observation timestamp is required")

    snapshot = factors.copy()
    print(
        f"[feature-history] append path={path.resolve()} input_rows={len(snapshot)} "
        f"source_observation={observed.isoformat()} input_empty={snapshot.empty}"
    )
    if "team" not in snapshot.columns:
        raise ValueError("Team factor snapshot requires a team column")
    snapshot["team"] = snapshot["team"].astype(str).str.strip()
    snapshot = snapshot[snapshot["team"].ne("") & snapshot["team"].ne("nan")].copy()
    snapshot["_team_key"] = snapshot["team"].str.casefold().str.replace(r"\s+", " ", regex=True)
    if snapshot["_team_key"].duplicated().any():
        raise ValueError("Team factor snapshot contains duplicate normalized team names")

    snapshot["season"] = int(season)
    snapshot["observed_at_utc"] = observed.isoformat()
    snapshot = snapshot.drop(columns=["_team_key"])

    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        previous = pd.read_csv(path)
        print(
            f"[feature-history] existing_rows={len(previous)} "
            f"existing_observations={sorted(previous['observed_at_utc'].dropna().astype(str).unique().tolist())[-3:]}"
        )
        combined = pd.concat([previous, snapshot], ignore_index=True, sort=False)
    else:
        previous = pd.DataFrame()
        combined = snapshot

    required = {"season", "team", "observed_at_utc"}
    if not required.issubset(combined.columns):
        raise ValueError("Feature history is missing its snapshot identity fields")
    combined["_team_key"] = combined["team"].astype(str).str.strip().str.casefold().str.replace(
        r"\s+", " ", regex=True
    )
    combined["_observed"] = pd.to_datetime(combined["observed_at_utc"], format="mixed", utc=True, errors="coerce")
    combined = combined.dropna(subset=["_observed"])
    combined = combined.drop_duplicates(
        subset=["season", "_team_key", "_observed"], keep="last"
    )
    combined = combined.sort_values(
        ["season", "_observed", "_team_key"], kind="stable"
    ).drop(columns=["_team_key", "_observed"])
    combined.to_csv(path, index=False)
    current_rows = int(
        pd.to_datetime(combined["observed_at_utc"], utc=True, errors="coerce")
        .eq(observed).sum()
    )
    persisted_rows = len(pd.read_csv(path))
    print(
        f"[feature-history] combined_rows={len(combined)} current_snapshot_rows={current_rows} "
        f"persisted_rows={persisted_rows} path_exists={path.is_file()}"
    )
    return combined


def select_team_factor_snapshot_asof(
    history: pd.DataFrame,
    team: str,
    season: int,
    tip_time_utc: str,
) -> dict | None:
    """Select the latest team snapshot strictly before tip; future rows are never eligible."""
    if history is None or history.empty:
        return None
    tip = pd.to_datetime(tip_time_utc, utc=True, errors="coerce")
    if pd.isna(tip):
        raise ValueError("A valid game tip timestamp is required")
    if not {"season", "team", "observed_at_utc"}.issubset(history.columns):
        raise ValueError("Feature history is missing snapshot identity fields")

    team_key = " ".join(str(team).strip().casefold().split())
    candidates = history.copy()
    candidates["_team_key"] = candidates["team"].astype(str).str.strip().str.casefold().str.replace(
        r"\s+", " ", regex=True
    )
    candidates["_observed"] = pd.to_datetime(
        candidates["observed_at_utc"], format="mixed", utc=True, errors="coerce"
    )
    candidates = candidates[
        (pd.to_numeric(candidates["season"], errors="coerce") == int(season))
        & (candidates["_team_key"] == team_key)
        & candidates["_observed"].notna()
        & (candidates["_observed"] < tip)
    ]
    if candidates.empty:
        return None
    row = candidates.sort_values("_observed", kind="stable").iloc[-1]
    return row.drop(labels=["_team_key", "_observed"]).to_dict()

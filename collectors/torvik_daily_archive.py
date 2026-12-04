"""Public daily Bart Torvik ratings archive for leakage-safe historical replay.

The upstream archive stores one team row per date. Each dated snapshot represents
the morning ratings for that date; a game uses only the snapshot from the prior
Eastern calendar day, never same-day or future ratings.
"""
from io import BytesIO
import pandas as pd

from collectors.http import SESSION

BASE_URL = "https://basketball-data.billmill.org/ncaam/torvik_ratings_daily"


def validate_daily_archive(frame: pd.DataFrame, season: int) -> pd.DataFrame:
    """Validate and normalize the public parquet archive without filling gaps."""
    if frame is None or frame.empty:
        raise ValueError("Torvik daily archive is empty")
    aliases = {
        "adj_oe": ("adj_oe", "adjoe", "adj_o"),
        "adj_de": ("adj_de", "adjde", "adj_d"),
        "adj_tempo": ("adj_tempo", "adjt", "adj_t"),
    }
    result = frame.copy()
    result.columns = [str(c).strip().lower() for c in result.columns]
    for target, choices in aliases.items():
        if target not in result.columns:
            found = next((name for name in choices if name in result.columns), None)
            if found:
                result[target] = result[found]
    required = {"date", "team", "adj_oe", "adj_de", "adj_tempo"}
    missing = required - set(result.columns)
    if missing:
        raise ValueError(f"Torvik daily archive missing columns: {sorted(missing)}")
    result["season"] = pd.to_numeric(result.get("season", season), errors="coerce")
    result["date"] = pd.to_datetime(result["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    result["team"] = result["team"].astype(str).str.strip()
    for column in ("adj_oe", "adj_de", "adj_tempo"):
        result[column] = pd.to_numeric(result[column], errors="coerce")
    result = result[
        result["season"].eq(int(season))
        & result["date"].notna()
        & result["team"].ne("")
        & result["team"].ne("nan")
    ].dropna(subset=["adj_oe", "adj_de", "adj_tempo"]).copy()
    result = result.drop_duplicates(["season", "date", "team"], keep="last")
    if result.empty:
        raise ValueError("Torvik daily archive has no valid rows for requested season")
    result["source"] = "billmill basketball-data Torvik daily archive"
    return result.sort_values(["date", "team"], kind="stable").reset_index(drop=True)


def fetch_daily_archive(season: int) -> pd.DataFrame:
    """Fetch the public season parquet and return normalized daily ratings."""
    url = f"{BASE_URL}/season={int(season)}/data.parquet"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "application/octet-stream,*/*",
        "Referer": "https://github.com/llimllib/nba_data/",
    }
    response = SESSION.get(url, headers=headers, timeout=60)
    if not response.ok:
        detail = " ".join(response.text[:240].split())
        raise RuntimeError(
            f"Torvik daily archive HTTP {response.status_code}: {detail or response.reason}"
        )
    return validate_daily_archive(pd.read_parquet(BytesIO(response.content)), season)


def update_daily_archive(path, incoming: pd.DataFrame) -> pd.DataFrame:
    """Append new daily rows, retaining one source row per season/date/team."""
    if incoming is None or incoming.empty:
        raise ValueError("Refusing to replace daily archive with empty input")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        old = pd.read_csv(path)
        combined = pd.concat([old, incoming], ignore_index=True, sort=False)
    else:
        combined = incoming.copy()
    required = {"season", "date", "team", "adj_oe", "adj_de", "adj_tempo"}
    if not required.issubset(combined.columns):
        raise ValueError("Persisted Torvik archive is missing required fields")
    combined["season"] = pd.to_numeric(combined["season"], errors="coerce")
    combined["date"] = pd.to_datetime(combined["date"], errors="coerce").dt.strftime("%Y-%m-%d")
    combined = combined.dropna(subset=["season", "date", "team", "adj_oe", "adj_de", "adj_tempo"])
    combined = combined.drop_duplicates(["season", "date", "team"], keep="last")
    combined = combined.sort_values(["season", "date", "team"], kind="stable")
    combined.to_csv(path, index=False)
    return combined.reset_index(drop=True)

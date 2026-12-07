"""Coverage audit for immutable pregame sportsbook snapshots."""
from pathlib import Path
import pandas as pd


COVERAGE_COLUMNS = [
    "period", "market", "rows", "unique_games", "pregame_rows",
    "post_tip_rows", "missing_timestamp_rows", "provider_timestamp_rows",
    "engine_observation_timestamp_rows", "games_with_pregame_snapshot",
    "pregame_game_coverage_pct", "distinct_capture_runs",
    "median_minutes_before_tip", "p90_minutes_before_tip",
    "paired_moneyline_games", "paired_moneyline_books",
    "median_home_away_capture_skew_minutes", "status",
]


def build_market_history_coverage(history_path: Path) -> pd.DataFrame:
    """Audit snapshot coverage without conflating provider and engine timestamps.

    Provider captured_at is preferred. If it is absent for a row, observed_at
    is used as a weaker engine-observation timestamp and explicitly counted.
    A row is pregame only when its effective timestamp is strictly before tip.
    This report does not infer opening/closing lines or betting value.
    """
    empty = pd.DataFrame(columns=COVERAGE_COLUMNS)
    if not history_path.exists():
        return empty
    try:
        frame = pd.read_csv(history_path, dtype={"game_id": "string"})
    except Exception:
        return empty
    required = {"game_id", "date", "period", "market"}
    if frame.empty or not required.issubset(frame.columns):
        return empty

    frame = frame.copy()
    frame["game_id"] = frame["game_id"].astype("string").str.strip()
    frame["period"] = frame["period"].astype("string").str.lower().str.strip()
    frame["market"] = frame["market"].astype("string").str.lower().str.strip()
    frame["_start"] = pd.to_datetime(frame["date"], format="mixed", utc=True, errors="coerce")

    provider_raw = frame["captured_at"] if "captured_at" in frame else pd.Series(pd.NA, index=frame.index)
    observed_raw = frame["observed_at"] if "observed_at" in frame else pd.Series(pd.NA, index=frame.index)
    provider_time = pd.to_datetime(provider_raw, format="mixed", utc=True, errors="coerce")
    observed_time = pd.to_datetime(observed_raw, format="mixed", utc=True, errors="coerce")
    has_provider = provider_time.notna()
    has_observation = observed_time.notna()
    frame["_capture"] = provider_time.where(has_provider, observed_time)
    frame["_timestamp_basis"] = "MISSING"
    frame.loc[has_provider, "_timestamp_basis"] = "PROVIDER_CAPTURED_AT"
    frame.loc[~has_provider & has_observation, "_timestamp_basis"] = "ENGINE_OBSERVED_AT"

    valid_ids = frame["game_id"].notna() & frame["game_id"].ne("")
    frame = frame[valid_ids & frame["period"].notna() & frame["market"].notna()].copy()
    if frame.empty:
        return empty

    frame["_pregame"] = (
        frame["_start"].notna() & frame["_capture"].notna()
        & frame["_capture"].lt(frame["_start"])
    )
    frame["_post_tip"] = (
        frame["_start"].notna() & frame["_capture"].notna()
        & frame["_capture"].ge(frame["_start"])
    )
    frame["_missing_time"] = frame["_start"].isna() | frame["_capture"].isna()
    frame["_minutes_before_tip"] = (
        (frame["_start"] - frame["_capture"]).dt.total_seconds() / 60.0
    )
    rows = []
    for (period, market), group in frame.groupby(["period", "market"], sort=True):
        pregame = group[group["_pregame"]]
        games = int(group["game_id"].nunique())
        pregame_games = int(pregame["game_id"].nunique())
        paired_games = paired_books = None
        median_skew = None
        if market == "moneyline" and {"book", "side"}.issubset(group.columns):
            quotes = pregame.copy()
            quotes["side"] = quotes["side"].astype("string").str.lower().str.strip()
            quotes["book"] = quotes["book"].astype("string").str.strip()
            quotes = quotes[
                quotes["side"].isin(["home", "away"])
                & quotes["book"].notna()
                & quotes["book"].ne("")
            ]
            quotes = quotes.sort_values("_capture", kind="stable").drop_duplicates(
                ["game_id", "book", "side"], keep="last"
            )
            paired = []
            for (game_id, book), book_rows in quotes.groupby(["game_id", "book"], sort=False):
                sides = book_rows.set_index("side")["_capture"]
                if "home" in sides.index and "away" in sides.index:
                    skew = abs((sides["home"] - sides["away"]).total_seconds()) / 60.0
                    paired.append((game_id, book, skew))
            paired_games = len({item[0] for item in paired})
            paired_books = len(paired)
            median_skew = round(float(pd.Series([item[2] for item in paired]).median()), 2) if paired else None

        lags = pregame["_minutes_before_tip"].dropna()
        provider_rows = int(group["_timestamp_basis"].eq("PROVIDER_CAPTURED_AT").sum())
        observation_rows = int(group["_timestamp_basis"].eq("ENGINE_OBSERVED_AT").sum())
        rows.append({
            "period": period,
            "market": market,
            "rows": int(len(group)),
            "unique_games": games,
            "pregame_rows": int(group["_pregame"].sum()),
            "post_tip_rows": int(group["_post_tip"].sum()),
            "missing_timestamp_rows": int(group["_missing_time"].sum()),
            "provider_timestamp_rows": provider_rows,
            "engine_observation_timestamp_rows": observation_rows,
            "games_with_pregame_snapshot": pregame_games,
            "pregame_game_coverage_pct": round(100.0 * pregame_games / games, 2) if games else None,
            "distinct_capture_runs": int(pregame["_capture"].nunique()),
            "median_minutes_before_tip": round(float(lags.median()), 2) if not lags.empty else None,
            "p90_minutes_before_tip": round(float(lags.quantile(0.9)), 2) if not lags.empty else None,
            "paired_moneyline_games": paired_games,
            "paired_moneyline_books": paired_books,
            "median_home_away_capture_skew_minutes": median_skew,
            "status": (
                "PROVIDER_TIMESTAMP_COVERAGE" if provider_rows and pregame_games
                else "ENGINE_OBSERVATION_ONLY" if observation_rows and pregame_games
                else "NO_VALID_PREGAME_SNAPSHOTS"
            ),
        })
    return pd.DataFrame(rows, columns=COVERAGE_COLUMNS)

"""Coverage audit for immutable pregame sportsbook snapshots."""
from pathlib import Path
import pandas as pd

from models.projection import _norm_team


COVERAGE_COLUMNS = [
    "period", "market", "rows", "unique_games", "pregame_rows",
    "post_tip_rows", "missing_timestamp_rows", "provider_timestamp_rows",
    "historical_snapshot_timestamp_rows", "engine_observation_timestamp_rows",
    "games_with_pregame_snapshot",
    "pregame_game_coverage_pct", "distinct_capture_runs",
    "median_minutes_before_tip", "p90_minutes_before_tip",
    "paired_moneyline_games", "paired_moneyline_books",
    "median_home_away_capture_skew_minutes",
    "schedule_games_in_period", "schedule_games_with_pregame_snapshot",
    "schedule_market_coverage_pct", "scheduled_games_without_pregame_snapshot",
    "archive_window_schedule_games", "archive_window_schedule_games_with_pregame_snapshot",
    "archive_window_schedule_market_coverage_pct",
    "archive_window_scheduled_games_without_pregame_snapshot",
    "market_games_not_in_schedule", "status",
]


def build_market_history_coverage(
    history_path: Path, schedule_path: Path | None = None,
) -> pd.DataFrame:
    """Audit snapshot coverage without conflating provider and engine timestamps.

    Provider captured_at is preferred. If it is absent for a row, observed_at
    is used as a weaker engine-observation timestamp and explicitly counted.
    A row is pregame only when its effective timestamp is strictly before tip.
    This report does not infer opening/closing lines or betting value.
    When schedule_path is supplied, the report retains market-specific
    schedule coverage over each market/period's observed date range and adds a
    full-archive-window denominator. The latter reveals dates with zero quotes
    for one market while other markets were being captured. Both can include
    non-D-I opponents if the schedule archive does.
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

    schedule = pd.DataFrame()
    if schedule_path is not None and schedule_path.exists():
        try:
            schedule = pd.read_csv(schedule_path, dtype={"game_id": "string"})
        except Exception:
            schedule = pd.DataFrame()
        if not {"date", "home_team", "away_team"}.issubset(schedule.columns):
            schedule = pd.DataFrame()
        elif not schedule.empty:
            schedule = schedule.copy()
            schedule["_local_date"] = pd.to_datetime(
                schedule["date"], format="mixed", errors="coerce"
            ).dt.strftime("%Y-%m-%d")
            schedule["_home_key"] = schedule["home_team"].map(_norm_team)
            schedule["_away_key"] = schedule["away_team"].map(_norm_team)
            schedule["_event_key"] = schedule.apply(
                lambda row: "|".join([
                    row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])
                ]) if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
                axis=1,
            )
            schedule = schedule[schedule["_event_key"].ne("")].copy()

    frame = frame.copy()
    frame["game_id"] = frame["game_id"].astype("string").str.strip()
    frame["period"] = frame["period"].astype("string").str.lower().str.strip()
    frame["market"] = frame["market"].astype("string").str.lower().str.strip()
    frame["_start"] = pd.to_datetime(frame["date"], format="mixed", utc=True, errors="coerce")

    provider_raw = frame["captured_at"] if "captured_at" in frame else pd.Series(pd.NA, index=frame.index)
    historical_raw = (
        frame["historical_snapshot_at"] if "historical_snapshot_at" in frame
        else pd.Series(pd.NA, index=frame.index)
    )
    observed_raw = frame["observed_at"] if "observed_at" in frame else pd.Series(pd.NA, index=frame.index)
    provider_time = pd.to_datetime(provider_raw, format="mixed", utc=True, errors="coerce")
    historical_time = pd.to_datetime(historical_raw, format="mixed", utc=True, errors="coerce")
    observed_time = pd.to_datetime(observed_raw, format="mixed", utc=True, errors="coerce")
    has_provider = provider_time.notna()
    has_historical = historical_time.notna()
    has_observation = observed_time.notna()
    # historical_snapshot_at is when the archived price was actually observed;
    # captured_at remains the bookmaker's last-update timestamp.
    frame["_capture"] = historical_time.where(
        has_historical, provider_time.where(has_provider, observed_time)
    )
    frame["_has_provider_timestamp"] = has_provider
    frame["_has_historical_snapshot_timestamp"] = has_historical
    frame["_has_engine_observation_timestamp"] = (
        ~has_historical & ~has_provider & has_observation
    )
    frame["_timestamp_basis"] = "MISSING"
    frame.loc[has_provider, "_timestamp_basis"] = "PROVIDER_CAPTURED_AT"
    frame.loc[~has_provider & has_observation, "_timestamp_basis"] = "ENGINE_OBSERVED_AT"
    frame.loc[has_historical, "_timestamp_basis"] = "HISTORICAL_SNAPSHOT_AT"

    valid_ids = frame["game_id"].notna() & frame["game_id"].ne("")
    frame = frame[valid_ids & frame["period"].notna() & frame["market"].notna()].copy()
    if frame.empty:
        return empty

    frame["_local_date"] = (
        frame["_start"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    if {"home_team", "away_team"}.issubset(frame.columns):
        frame["_home_key"] = frame["home_team"].map(_norm_team)
        frame["_away_key"] = frame["away_team"].map(_norm_team)
        frame["_event_key"] = frame.apply(
            lambda row: "|".join([
                row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])
            ]) if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
            axis=1,
        )
    else:
        frame["_event_key"] = ""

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
    # Use the complete observed history window across all markets. Deriving
    # the window separately per market hides dates where that market had zero
    # snapshots but another market did have observations.
    history_dates = frame["_local_date"].dropna()
    history_start = history_dates.min() if not history_dates.empty else None
    history_end = history_dates.max() if not history_dates.empty else None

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
        schedule_games = schedule_with_snapshot = scheduled_missing = market_not_scheduled = None
        archive_schedule_games = archive_schedule_with_snapshot = archive_scheduled_missing = None
        if not schedule.empty and history_start is not None and history_end is not None:
            dates = group["_local_date"].dropna()
            period_schedule = schedule[
                schedule["_local_date"].between(dates.min(), dates.max())
            ] if not dates.empty else schedule.iloc[0:0]
            archive_schedule = schedule[
                schedule["_local_date"].between(history_start, history_end)
            ]
            schedule_keys = set(period_schedule["_event_key"])
            archive_schedule_keys = set(archive_schedule["_event_key"])
            market_keys = set(pregame.loc[pregame["_event_key"].ne(""), "_event_key"])
            schedule_games = len(schedule_keys)
            schedule_with_snapshot = len(schedule_keys & market_keys)
            scheduled_missing = len(schedule_keys - market_keys)
            archive_schedule_games = len(archive_schedule_keys)
            archive_schedule_with_snapshot = len(archive_schedule_keys & market_keys)
            archive_scheduled_missing = len(archive_schedule_keys - market_keys)
            market_not_scheduled = len(market_keys - archive_schedule_keys)
        provider_rows = int(group["_has_provider_timestamp"].sum())
        historical_rows = int(group["_has_historical_snapshot_timestamp"].sum())
        observation_rows = int(group["_has_engine_observation_timestamp"].sum())
        rows.append({
            "period": period,
            "market": market,
            "rows": int(len(group)),
            "unique_games": games,
            "pregame_rows": int(group["_pregame"].sum()),
            "post_tip_rows": int(group["_post_tip"].sum()),
            "missing_timestamp_rows": int(group["_missing_time"].sum()),
            "provider_timestamp_rows": provider_rows,
            "historical_snapshot_timestamp_rows": historical_rows,
            "engine_observation_timestamp_rows": observation_rows,
            "games_with_pregame_snapshot": pregame_games,
            "pregame_game_coverage_pct": round(100.0 * pregame_games / games, 2) if games else None,
            "distinct_capture_runs": int(pregame["_capture"].nunique()),
            "median_minutes_before_tip": round(float(lags.median()), 2) if not lags.empty else None,
            "p90_minutes_before_tip": round(float(lags.quantile(0.9)), 2) if not lags.empty else None,
            "paired_moneyline_games": paired_games,
            "paired_moneyline_books": paired_books,
            "median_home_away_capture_skew_minutes": median_skew,
            "schedule_games_in_period": schedule_games,
            "schedule_games_with_pregame_snapshot": schedule_with_snapshot,
            "schedule_market_coverage_pct": (
                round(100.0 * schedule_with_snapshot / schedule_games, 2)
                if schedule_games else None
            ),
            "scheduled_games_without_pregame_snapshot": scheduled_missing,
            "archive_window_schedule_games": archive_schedule_games,
            "archive_window_schedule_games_with_pregame_snapshot": archive_schedule_with_snapshot,
            "archive_window_schedule_market_coverage_pct": (
                round(100.0 * archive_schedule_with_snapshot / archive_schedule_games, 2)
                if archive_schedule_games else None
            ),
            "archive_window_scheduled_games_without_pregame_snapshot": archive_scheduled_missing,
            "market_games_not_in_schedule": market_not_scheduled,
            "status": (
                "HISTORICAL_SNAPSHOT_TIMESTAMP_COVERAGE" if historical_rows and pregame_games
                else "PROVIDER_TIMESTAMP_COVERAGE" if provider_rows and pregame_games
                else "ENGINE_OBSERVATION_ONLY" if observation_rows and pregame_games
                else "NO_VALID_PREGAME_SNAPSHOTS"
            ),
        })
    return pd.DataFrame(rows, columns=COVERAGE_COLUMNS)


MISSING_MARKET_EVENT_COLUMNS = [
    "schedule_game_id", "date", "home_team", "away_team", "event_key",
    "period", "market", "coverage_status", "archive_start_date", "archive_end_date",
]


def build_missing_market_schedule_events(
    history_path: Path,
    schedule_path: Path,
    period: str = "ft",
    market: str = "moneyline",
) -> pd.DataFrame:
    """List scheduled events without a strictly pregame market snapshot.

    Full-game moneyline coverage requires both home and away quotes from at
    least one named sportsbook; a lone side or blank book does not count.

    The schedule denominator spans the full date window observed anywhere in
    the odds archive, so a market with zero rows on a date cannot hide that
    date from its own missing-event audit.
    """
    empty = pd.DataFrame(columns=MISSING_MARKET_EVENT_COLUMNS)
    if not history_path.exists() or not schedule_path.exists():
        return empty
    try:
        history = pd.read_csv(history_path, dtype={"game_id": "string"})
        schedule = pd.read_csv(schedule_path, dtype={"game_id": "string"})
    except Exception:
        return empty
    if history.empty or schedule.empty:
        return empty
    if not {"game_id", "date", "period", "market"}.issubset(history.columns):
        return empty
    if not {"date", "home_team", "away_team"}.issubset(schedule.columns):
        return empty

    history = history.copy()
    history["_start"] = pd.to_datetime(history["date"], format="mixed", utc=True, errors="coerce")
    provider = history["captured_at"] if "captured_at" in history else pd.Series(pd.NA, index=history.index)
    historical = (
        history["historical_snapshot_at"] if "historical_snapshot_at" in history
        else pd.Series(pd.NA, index=history.index)
    )
    observed = history["observed_at"] if "observed_at" in history else pd.Series(pd.NA, index=history.index)
    provider_time = pd.to_datetime(provider, format="mixed", utc=True, errors="coerce")
    historical_time = pd.to_datetime(historical, format="mixed", utc=True, errors="coerce")
    observed_time = pd.to_datetime(observed, format="mixed", utc=True, errors="coerce")
    history["_capture"] = historical_time.where(
        historical_time.notna(), provider_time.where(provider_time.notna(), observed_time)
    )
    history["_local_date"] = (
        history["_start"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )
    history_dates = history["_local_date"].dropna()
    if history_dates.empty:
        return empty
    archive_start, archive_end = history_dates.min(), history_dates.max()

    schedule = schedule.copy()
    schedule["_local_date"] = pd.to_datetime(
        schedule["date"], format="mixed", errors="coerce"
    ).dt.strftime("%Y-%m-%d")
    schedule["_home_key"] = schedule["home_team"].map(_norm_team)
    schedule["_away_key"] = schedule["away_team"].map(_norm_team)
    schedule["_event_key"] = schedule.apply(
        lambda row: "|".join([
            row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])
        ]) if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )
    schedule = schedule[
        schedule["_event_key"].ne("")
        & schedule["_local_date"].between(archive_start, archive_end)
    ].copy().drop_duplicates("_event_key", keep="last")
    if schedule.empty:
        return empty

    history["period"] = history["period"].astype("string").str.lower().str.strip()
    history["market"] = history["market"].astype("string").str.lower().str.strip()
    history["_home_key"] = history["home_team"].map(_norm_team) if "home_team" in history else ""
    history["_away_key"] = history["away_team"].map(_norm_team) if "away_team" in history else ""
    history["_event_key"] = history.apply(
        lambda row: "|".join([
            row["_local_date"], *sorted([row["_home_key"], row["_away_key"]])
        ]) if pd.notna(row["_local_date"]) and row["_home_key"] and row["_away_key"] else "",
        axis=1,
    )
    pregame = history[
        history["period"].eq(str(period).lower())
        & history["market"].eq(str(market).lower())
        & history["_start"].notna()
        & history["_capture"].notna()
        & history["_capture"].lt(history["_start"])
        & history["_event_key"].ne("")
    ]
    if str(market).lower() == "moneyline":
        if not {"book", "side"}.issubset(pregame.columns):
            return empty
        pregame["book"] = pregame["book"].astype("string").str.strip()
        pregame["side"] = pregame["side"].astype("string").str.lower().str.strip()
        pregame = pregame[
            pregame["book"].notna() & pregame["book"].ne("")
            & pregame["side"].isin(["home", "away"])
        ].sort_values("_capture", kind="stable").drop_duplicates(
            ["_event_key", "book", "side"], keep="last"
        )
        captured_events = {
            event_key
            for (event_key, _book), quotes in pregame.groupby(["_event_key", "book"], sort=False)
            if {"home", "away"}.issubset(set(quotes["side"]))
        }
    else:
        captured_events = set(pregame["_event_key"])
    missing = schedule[~schedule["_event_key"].isin(captured_events)].copy()
    if missing.empty:
        return empty

    output = []
    for _, row in missing.sort_values(["_local_date", "_home_key", "_away_key"]).iterrows():
        output.append({
            "schedule_game_id": str(row.get("game_id", "")),
            "date": row["_local_date"],
            "home_team": str(row["home_team"]),
            "away_team": str(row["away_team"]),
            "event_key": row["_event_key"],
            "period": str(period).lower(),
            "market": str(market).lower(),
            "coverage_status": (
                "MISSING_PAIRED_SAME_BOOK_PREGAME_QUOTE"
                if str(market).lower() == "moneyline"
                else "MISSING_STRICT_PREGAME_SNAPSHOT"
            ),
            "archive_start_date": archive_start,
            "archive_end_date": archive_end,
        })
    return pd.DataFrame(output, columns=MISSING_MARKET_EVENT_COLUMNS)




SNAPSHOT_DEPTH_COLUMNS = [
    "game_id", "event_date_eastern", "home_team", "away_team", "period", "market",
    "tip_utc", "quote_rows", "pregame_quote_rows", "post_tip_quote_rows",
    "missing_timestamp_rows", "provider_timestamp_rows",
    "historical_snapshot_timestamp_rows", "engine_observation_timestamp_rows",
    "distinct_pregame_capture_timestamps",
    "distinct_pregame_books", "pregame_sides_seen", "paired_moneyline_books",
    "median_home_away_capture_skew_minutes", "first_pregame_capture_utc",
    "last_pregame_capture_utc", "first_capture_minutes_before_tip",
    "last_capture_minutes_before_tip", "status",
]


def build_pregame_market_snapshot_depth(history_path: Path) -> pd.DataFrame:
    """Return one strict pregame snapshot-depth row per game/period/market.

    Provider captured_at is preferred; observed_at is a labeled fallback.
    Quotes at or after tip are never counted as pregame. Capture runs count
    distinct effective timestamps, not quote rows or sportsbook count.
    """
    empty = pd.DataFrame(columns=SNAPSHOT_DEPTH_COLUMNS)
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
    frame["_tip"] = pd.to_datetime(frame["date"], format="mixed", utc=True, errors="coerce")
    provider_raw = (
        frame["captured_at"] if "captured_at" in frame
        else pd.Series(pd.NA, index=frame.index)
    )
    historical_raw = (
        frame["historical_snapshot_at"] if "historical_snapshot_at" in frame
        else pd.Series(pd.NA, index=frame.index)
    )
    observed_raw = (
        frame["observed_at"] if "observed_at" in frame
        else pd.Series(pd.NA, index=frame.index)
    )
    provider_time = pd.to_datetime(provider_raw, format="mixed", utc=True, errors="coerce")
    historical_time = pd.to_datetime(historical_raw, format="mixed", utc=True, errors="coerce")
    observed_time = pd.to_datetime(observed_raw, format="mixed", utc=True, errors="coerce")
    frame["_capture"] = historical_time.where(
        historical_time.notna(), provider_time.where(provider_time.notna(), observed_time)
    )
    frame["_has_provider_timestamp"] = provider_time.notna()
    frame["_has_historical_snapshot_timestamp"] = historical_time.notna()
    frame["_has_engine_observation_timestamp"] = (
        historical_time.isna() & provider_time.isna() & observed_time.notna()
    )
    frame["_basis"] = "MISSING"
    frame.loc[provider_time.notna(), "_basis"] = "PROVIDER_CAPTURED_AT"
    frame.loc[provider_time.isna() & observed_time.notna(), "_basis"] = "ENGINE_OBSERVED_AT"
    frame.loc[historical_time.notna(), "_basis"] = "HISTORICAL_SNAPSHOT_AT"
    valid = (
        frame["game_id"].notna() & frame["game_id"].ne("")
        & frame["period"].notna() & frame["market"].notna()
    )
    frame = frame.loc[valid].copy()
    if frame.empty:
        return empty

    frame["_pregame"] = (
        frame["_tip"].notna() & frame["_capture"].notna()
        & frame["_capture"].lt(frame["_tip"])
    )
    frame["_post_tip"] = (
        frame["_tip"].notna() & frame["_capture"].notna()
        & frame["_capture"].ge(frame["_tip"])
    )
    frame["_missing"] = frame["_tip"].isna() | frame["_capture"].isna()
    frame["_lead_minutes"] = (
        (frame["_tip"] - frame["_capture"]).dt.total_seconds() / 60.0
    )
    frame["_local_date"] = (
        frame["_tip"].dt.tz_convert("America/New_York").dt.strftime("%Y-%m-%d")
    )

    output = []
    for (game_id, period, market), group in frame.groupby(
        ["game_id", "period", "market"], sort=True
    ):
        pregame = group[group["_pregame"]].copy()
        captures = pregame["_capture"].dropna().drop_duplicates().sort_values()
        books = (
            pregame["book"].astype("string").str.strip()
            if "book" in pregame else pd.Series(dtype="string")
        )
        distinct_books = sorted(
            value for value in books.dropna().unique().tolist() if value
        )
        sides = (
            pregame["side"].astype("string").str.lower().str.strip()
            if "side" in pregame else pd.Series(dtype="string")
        )
        sides_seen = sorted(value for value in sides.dropna().unique().tolist() if value)
        paired_skews = []
        paired_books = 0
        if market == "moneyline" and {"book", "side"}.issubset(pregame.columns):
            quote_rows = pregame.copy()
            quote_rows["book"] = quote_rows["book"].astype("string").str.strip()
            quote_rows["side"] = quote_rows["side"].astype("string").str.lower().str.strip()
            quote_rows = quote_rows[
                quote_rows["book"].notna() & quote_rows["book"].ne("")
                & quote_rows["side"].isin(["home", "away"])
            ].sort_values("_capture", kind="stable").drop_duplicates(
                ["book", "side"], keep="last"
            )
            for _, book_rows in quote_rows.groupby("book", sort=False):
                side_times = book_rows.set_index("side")["_capture"]
                if "home" in side_times.index and "away" in side_times.index:
                    paired_books += 1
                    paired_skews.append(
                        abs((side_times["home"] - side_times["away"]).total_seconds()) / 60.0
                    )
        leads = pregame["_lead_minutes"].dropna()
        tip = group["_tip"].dropna()
        output.append({
            "game_id": str(game_id),
            "event_date_eastern": str(group["_local_date"].dropna().iloc[0])
            if group["_local_date"].notna().any() else None,
            "home_team": str(group["home_team"].dropna().iloc[0])
            if "home_team" in group and group["home_team"].notna().any() else None,
            "away_team": str(group["away_team"].dropna().iloc[0])
            if "away_team" in group and group["away_team"].notna().any() else None,
            "period": str(period),
            "market": str(market),
            "tip_utc": tip.iloc[0].isoformat() if not tip.empty else None,
            "quote_rows": int(len(group)),
            "pregame_quote_rows": int(group["_pregame"].sum()),
            "post_tip_quote_rows": int(group["_post_tip"].sum()),
            "missing_timestamp_rows": int(group["_missing"].sum()),
            "provider_timestamp_rows": int(group["_has_provider_timestamp"].sum()),
            "historical_snapshot_timestamp_rows": int(group["_has_historical_snapshot_timestamp"].sum()),
            "engine_observation_timestamp_rows": int(group["_has_engine_observation_timestamp"].sum()),
            "distinct_pregame_capture_timestamps": int(captures.nunique()),
            "distinct_pregame_books": len(distinct_books),
            "pregame_sides_seen": "|".join(sides_seen),
            "paired_moneyline_books": paired_books if market == "moneyline" else None,
            "median_home_away_capture_skew_minutes": (
                round(float(pd.Series(paired_skews).median()), 2) if paired_skews else None
            ),
            "first_pregame_capture_utc": captures.iloc[0].isoformat() if not captures.empty else None,
            "last_pregame_capture_utc": captures.iloc[-1].isoformat() if not captures.empty else None,
            "first_capture_minutes_before_tip": round(float(leads.max()), 2) if not leads.empty else None,
            "last_capture_minutes_before_tip": round(float(leads.min()), 2) if not leads.empty else None,
            "status": (
                "STRICT_PREGAME_SNAPSHOTS" if not pregame.empty
                else "NO_VALID_PREGAME_SNAPSHOT"
            ),
        })
    return pd.DataFrame(output, columns=SNAPSHOT_DEPTH_COLUMNS)


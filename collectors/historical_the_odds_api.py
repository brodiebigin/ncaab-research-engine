"""Cost-capped historical NCAAB market snapshot backfill via The Odds API.

This is deliberately opt-in: dry-run planning makes no provider calls, and
execution refuses to start when the estimated credit cost exceeds the caller's
explicit budget. Only featured full-game markets are supported here.
"""
from datetime import date, datetime, time, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import json

import pandas as pd

from collectors.http import get_json
from collectors.the_odds_api import BASE, SPORT, MARKETS, normalize_events


def parse_snapshot_hours(value):
    """Parse comma-separated local hours, rejecting duplicates and invalid values."""
    if isinstance(value, str):
        raw = [part.strip() for part in value.split(",") if part.strip()]
    else:
        raw = list(value)
    hours = [int(item) for item in raw]
    if not hours or any(hour < 0 or hour > 23 for hour in hours):
        raise ValueError("snapshot hours must contain one or more integers from 0 to 23")
    if len(set(hours)) != len(hours):
        raise ValueError("snapshot hours must be unique")
    return tuple(sorted(hours))


def build_snapshot_schedule(start_date, end_date, snapshot_hours_et=(10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22),
                            timezone_name="America/New_York"):
    """Build fixed local-time snapshot requests over an inclusive date range."""
    start = date.fromisoformat(str(start_date)) if not isinstance(start_date, date) else start_date
    end = date.fromisoformat(str(end_date)) if not isinstance(end_date, date) else end_date
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    hours = parse_snapshot_hours(snapshot_hours_et)
    zone = ZoneInfo(timezone_name)
    requests = []
    current = start
    while current <= end:
        for hour in hours:
            local = datetime.combine(current, time(hour=hour), tzinfo=zone)
            requests.append(local.astimezone(timezone.utc))
        current += timedelta(days=1)
    return requests


def estimate_historical_credits(snapshot_count, markets=MARKETS, regions="us"):
    """The Odds API historical featured-odds cost: 10 credits per market/region."""
    region_count = len([part for part in str(regions).split(",") if part.strip()])
    return int(snapshot_count) * 10 * len(tuple(markets)) * region_count


def _parse_utc(value):
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    return None if pd.isna(parsed) else parsed


def fetch_historical_snapshot(api_key, requested_at, markets=MARKETS, regions="us"):
    """Fetch one historical featured-market snapshot and retain only strict pregame quotes."""
    if not api_key:
        raise ValueError("THE_ODDS_API_KEY is required for historical odds retrieval")
    requested = pd.Timestamp(requested_at)
    requested = requested.tz_localize("UTC") if requested.tzinfo is None else requested.tz_convert("UTC")
    market_list = tuple(markets)
    if not market_list or any(market not in MARKETS for market in market_list):
        raise ValueError("Only supported featured markets are allowed: h2h, spreads, totals")
    params = {
        "apiKey": api_key,
        "regions": regions,
        "markets": ",".join(market_list),
        "oddsFormat": "american",
        "dateFormat": "iso",
        "date": requested.isoformat().replace("+00:00", "Z"),
    }
    try:
        payload = get_json(f"{BASE}/historical/sports/{SPORT}/odds", params=params)
    except Exception as exc:
        response = getattr(exc, "response", None)
        status_code = getattr(response, "status_code", None)
        detail = f"HTTP {status_code}" if status_code else "request failed"
        raise RuntimeError(
            f"The Odds API historical request failed ({detail}); request URL and credentials were redacted."
        ) from None
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("The Odds API historical endpoint returned an invalid snapshot envelope")

    snapshot_at = _parse_utc(payload.get("timestamp"))
    if snapshot_at is None:
        raise ValueError("The Odds API historical response omitted a valid snapshot timestamp")
    if snapshot_at > requested:
        raise ValueError("The Odds API returned a snapshot later than the requested historical timestamp")
    normalized = normalize_events(payload["data"])
    retained = []
    post_tip = missing_timestamps = 0
    for row in normalized:
        tip = _parse_utc(row.get("date"))
        captured = _parse_utc(row.get("captured_at"))
        if tip is None or captured is None:
            missing_timestamps += 1
            continue
        # A provider quote and its archived snapshot must both precede tip-off.
        if snapshot_at >= tip or captured >= tip or captured > snapshot_at:
            post_tip += 1
            continue
        row["source"] = "The Odds API historical"
        row["historical_snapshot_at"] = snapshot_at.isoformat()
        row["historical_snapshot_requested_at"] = requested.isoformat()
        row["snapshot_type"] = "HISTORICAL_FEATURED_MARKET"
        retained.append(row)

    return retained, {
        "status": "OK" if retained else "EMPTY",
        "requested_at_utc": requested.isoformat(),
        "snapshot_at_utc": snapshot_at.isoformat(),
        "previous_timestamp": payload.get("previous_timestamp"),
        "next_timestamp": payload.get("next_timestamp"),
        "events_returned": len(payload["data"]),
        "normalized_quote_rows": len(normalized),
        "pregame_quote_rows_retained": len(retained),
        "post_tip_or_invalid_snapshot_rows_excluded": post_tip,
        "missing_tip_or_provider_timestamp_rows_excluded": missing_timestamps,
        "markets": list(market_list),
        "regions": regions,
    }


def append_historical_rows(path, rows):
    """Append historical snapshots without collapsing distinct capture times."""
    path = Path(path)
    incoming = pd.DataFrame(rows)
    if incoming.empty:
        return {"appended_rows": 0, "total_rows": 0, "duplicates_removed": 0}
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pd.read_csv(path, dtype={"game_id": "string"})
    else:
        existing = pd.DataFrame()
    combined = pd.concat([existing, incoming], ignore_index=True, sort=False)
    identity = [
        column for column in (
            "game_id", "book", "period", "market", "side", "line", "odds",
            "captured_at", "historical_snapshot_at",
        ) if column in combined.columns
    ]
    existing_unique = existing.drop_duplicates(identity, keep="last") if identity and not existing.empty else existing
    before = len(combined)
    combined = combined.drop_duplicates(identity, keep="last") if identity else combined
    combined.to_csv(path, index=False)
    return {
        "appended_rows": int(max(0, len(combined) - len(existing_unique))),
        "total_rows": int(len(combined)),
        "duplicates_removed": int(before - len(combined)),
    }


def run_historical_backfill(api_key, start_date, end_date, snapshot_hours_et=(10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22),
                            max_credits=3900, execute=False, output_path=None,
                            markets=MARKETS, regions="us"):
    """Plan or execute a historical snapshot backfill under an explicit credit ceiling."""
    schedule = build_snapshot_schedule(start_date, end_date, snapshot_hours_et)
    estimated = estimate_historical_credits(len(schedule), markets=markets, regions=regions)
    plan = {
        "status": "DRY_RUN" if not execute else "READY",
        "start_date": str(start_date),
        "end_date": str(end_date),
        "snapshot_hours_et": list(parse_snapshot_hours(snapshot_hours_et)),
        "snapshot_requests": len(schedule),
        "markets": list(markets),
        "regions": regions,
        "estimated_max_credits": estimated,
        "max_credits": int(max_credits),
        "historical_api_note": "Historical odds retrieval requires a paid The Odds API usage plan.",
    }
    if estimated > int(max_credits):
        raise ValueError(
            f"Estimated historical API cost {estimated} exceeds max_credits={int(max_credits)}; "
            "no provider requests were made."
        )
    if not execute:
        return {**plan, "status": "DRY_RUN_NO_API_CALLS", "rows_retained": 0}
    if not api_key:
        raise ValueError("THE_ODDS_API_KEY is required; no provider requests were made.")

    all_rows, snapshots, errors = [], [], []
    for requested_at in schedule:
        try:
            rows, metadata = fetch_historical_snapshot(
                api_key, requested_at, markets=markets, regions=regions
            )
            all_rows.extend(rows)
            snapshots.append(metadata)
        except Exception as exc:
            errors.append({
                "requested_at_utc": requested_at.isoformat(),
                "error": str(exc)[:240],
            })
    append_result = (
        append_historical_rows(output_path, all_rows)
        if output_path is not None and all_rows else
        {"appended_rows": 0, "total_rows": None, "duplicates_removed": 0}
    )
    return {
        **plan,
        "status": "PARTIAL" if errors else "COMPLETE",
        "snapshots_succeeded": len(snapshots),
        "snapshots_failed": len(errors),
        "rows_retained": len(all_rows),
        "append_result": append_result,
        "snapshot_results": snapshots,
        "errors": errors,
    }


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Cost-capped The Odds API historical NCAAB snapshot backfill")
    parser.add_argument("--start-date", required=True, help="Inclusive Eastern slate date, YYYY-MM-DD")
    parser.add_argument("--end-date", required=True, help="Inclusive Eastern slate date, YYYY-MM-DD")
    parser.add_argument("--snapshot-hours-et", default="10,11,12,13,14,15,16,17,18,19,20,21,22",
                        help="Comma-separated Eastern local hours; default: hourly 10 through 22")
    parser.add_argument("--max-credits", type=int, default=3900,
                        help="Hard maximum estimated provider credits; default: 3900 (10 dates x 13 snapshots x 3 markets)")
    parser.add_argument("--markets", default="h2h,spreads,totals",
                        help="Featured markets only: h2h,spreads,totals")
    parser.add_argument("--regions", default="us")
    parser.add_argument("--execute", action="store_true",
                        help="Actually call the paid historical endpoint; otherwise dry-run only")
    parser.add_argument("--output", default="data/odds_history.csv")
    args = parser.parse_args()
    result = run_historical_backfill(
        api_key=__import__("os").getenv("THE_ODDS_API_KEY", ""),
        start_date=args.start_date,
        end_date=args.end_date,
        snapshot_hours_et=args.snapshot_hours_et,
        max_credits=args.max_credits,
        execute=args.execute,
        output_path=args.output,
        markets=tuple(part.strip() for part in args.markets.split(",") if part.strip()),
        regions=args.regions,
    )
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()

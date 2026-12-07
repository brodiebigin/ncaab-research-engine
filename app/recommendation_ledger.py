"""Append-only audit trail for every recommendation, parlay leg, and wager event.

Rows are immutable observations. Corrections, placements, and settlements are
new events linked by recommendation_id; historical recommendations are never
rewritten to match a later price or outcome.
"""
from pathlib import Path
import pandas as pd

RECOMMENDATION_EVENT_FIELDS = [
    "event_id", "recommendation_id", "event_type", "recorded_at_utc",
    "game_date", "game_id", "away_team", "home_team", "tip_time_utc",
    "purpose", "bucket", "market", "period", "side", "line",
    "line_convention", "book", "odds", "odds_format", "quote_timestamp_utc",
    "model_version", "model_probability", "probability_status",
    "break_even_probability", "estimated_ev_per_unit", "confidence",
    "rank", "stake_units", "placed_by_user", "result", "profit_units",
    "parlay_id", "thesis", "countercase", "invalidation_conditions",
    "source_urls", "notes", "supersedes_event_id",
]

EVENT_TYPES = {"recommendation", "placement", "settlement", "correction", "withdrawal"}
PURPOSES = {"likely_winner", "straight_bet", "parlay_leg", "underdog", "total", "first_half", "pass", "other"}
BUCKETS = {"official", "b_tier", "research", "user_placed", "pass", "model_only"}


def _clean(value):
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()


def _aware_utc_timestamp(value, field):
    """Parse a timezone-aware timestamp; naive local times are not auditable."""
    from datetime import datetime, timezone

    raw = _clean(value)
    if not raw:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp")
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field} must be a timezone-aware ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must include a timezone offset")
    return parsed.astimezone(timezone.utc)


def validate_recommendation_event(event):
    """Validate provenance and classification without fabricating missing values."""
    missing = [key for key in ("event_id", "event_type", "recorded_at_utc", "game_date",
                               "game_id", "purpose", "bucket") if not _clean(event.get(key))]
    if missing:
        raise ValueError("Missing required recommendation event fields: " + ", ".join(missing))
    if _clean(event["event_type"]).lower() not in EVENT_TYPES:
        raise ValueError("Unsupported event_type")
    if _clean(event["purpose"]).lower() not in PURPOSES:
        raise ValueError("Unsupported purpose")
    if _clean(event["bucket"]).lower() not in BUCKETS:
        raise ValueError("Unsupported bucket")

    event_type = _clean(event["event_type"]).lower()
    recorded_at = _aware_utc_timestamp(event.get("recorded_at_utc"), "recorded_at_utc")
    if event_type == "recommendation" and _clean(event["purpose"]).lower() != "pass":
        quote_at = _aware_utc_timestamp(event.get("quote_timestamp_utc"), "quote_timestamp_utc")
        if quote_at > recorded_at:
            raise ValueError("Recommendation cannot be recorded before its quoted price was observed")
        tip_value = _clean(event.get("tip_time_utc"))
        if tip_value:
            tip_at = _aware_utc_timestamp(tip_value, "tip_time_utc")
            if recorded_at >= tip_at:
                raise ValueError("Recommendation must be recorded before scheduled tip time")
        required = ("market", "side", "book", "odds", "odds_format", "quote_timestamp_utc")
        absent = [key for key in required if not _clean(event.get(key))]
        if absent:
            raise ValueError("Executable recommendation requires exact market/price provenance: " + ", ".join(absent))
    if _clean(event.get("odds_format")) and _clean(event["odds_format"]).lower() not in {"american", "decimal"}:
        raise ValueError("odds_format must be american or decimal")
    if _clean(event.get("probability_status")).upper() in {"CALIBRATED", "VALIDATED"}:
        if not _clean(event.get("model_probability")):
            raise ValueError("A calibrated probability status requires a probability")
    return {field: _clean(event.get(field)) for field in RECOMMENDATION_EVENT_FIELDS}


def append_recommendation_events(path: Path, events):
    """Append new event IDs; exact replays are idempotent, conflicting IDs fail."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    incoming = [validate_recommendation_event(row) for row in (events or [])]
    if not incoming:
        if not path.exists():
            pd.DataFrame(columns=RECOMMENDATION_EVENT_FIELDS).to_csv(path, index=False)
        return {"appended": 0, "duplicates": 0, "total": 0}

    existing = pd.read_csv(path, dtype=str).fillna("") if path.exists() else pd.DataFrame(columns=RECOMMENDATION_EVENT_FIELDS)
    for field in RECOMMENDATION_EVENT_FIELDS:
        if field not in existing:
            existing[field] = ""
    by_id = {row["event_id"]: row for row in existing[RECOMMENDATION_EVENT_FIELDS].to_dict("records")}
    additions, duplicates = [], 0
    for row in incoming:
        previous = by_id.get(row["event_id"])
        if previous is not None:
            if previous != row:
                raise ValueError(f"Conflicting reuse of immutable event_id: {row['event_id']}")
            duplicates += 1
            continue
        by_id[row["event_id"]] = row
        additions.append(row)

    if additions:
        combined = pd.concat(
            [existing[RECOMMENDATION_EVENT_FIELDS], pd.DataFrame(additions, columns=RECOMMENDATION_EVENT_FIELDS)],
            ignore_index=True,
        )
        combined.to_csv(path, index=False)
    elif not path.exists():
        pd.DataFrame(columns=RECOMMENDATION_EVENT_FIELDS).to_csv(path, index=False)
    return {"appended": len(additions), "duplicates": duplicates, "total": len(by_id)}


def build_legacy_recommendation_migration_audit(tracker_dir: Path) -> pd.DataFrame:
    """Audit legacy official/B-tier rows without silently inventing event provenance.

    User-placed tickets are deliberately excluded: they remain a separate ledger.
    Rows are marked READY_FOR_REVIEW only when all immutable recommendation
    provenance validates; this function never writes or migrates events.
    """
    columns = [
        "source_file", "source_row", "bucket", "game_date", "game_id",
        "away_team", "home_team", "market", "period", "side", "line",
        "book", "odds", "odds_format", "missing_fields",
        "validation_error", "migration_status",
    ]
    tracker_dir = Path(tracker_dir)
    output = []
    sources = (
        ("official_picks.csv", "official"),
        ("b_tier_picks.csv", "b_tier"),
    )
    required = (
        "game_date", "game_id", "purpose", "bucket", "recorded_at_utc",
        "market", "side", "book", "odds", "odds_format", "quote_timestamp_utc",
    )
    for filename, bucket in sources:
        path = tracker_dir / filename
        if not path.exists():
            continue
        try:
            legacy = pd.read_csv(path, dtype=str).fillna("")
        except Exception as exc:
            output.append({
                "source_file": filename, "source_row": 0, "bucket": bucket,
                "missing_fields": "", "validation_error": f"CSV_READ_ERROR: {str(exc)[:180]}",
                "migration_status": "BLOCKED_INVALID_SOURCE",
            })
            continue
        for index, row in legacy.iterrows():
            def first_value(*keys):
                for key in keys:
                    value = _clean(row.get(key))
                    if value:
                        return value
                return ""

            event = {
                "event_id": f"legacy-audit-{bucket}-{index + 2}",
                "recommendation_id": f"legacy-audit-{bucket}-{index + 2}",
                "event_type": "recommendation",
                "recorded_at_utc": first_value("recorded_at_utc", "recommended_at_utc"),
                "game_date": first_value("game_date", "date"),
                "game_id": first_value("game_id"),
                "away_team": first_value("away_team"),
                "home_team": first_value("home_team"),
                "purpose": first_value("purpose"),
                "bucket": bucket,
                "market": first_value("market"),
                "period": first_value("period"),
                "side": first_value("side"),
                "line": first_value("line"),
                "line_convention": first_value("line_convention"),
                "book": first_value("book"),
                "odds": first_value("odds"),
                "odds_format": first_value("odds_format"),
                "quote_timestamp_utc": first_value("quote_timestamp_utc"),
                "model_version": first_value("model_version"),
                "model_probability": first_value("model_probability"),
                "tip_time_utc": first_value("tip_time_utc"),
                "probability_status": first_value("probability_status"),
                "source_urls": first_value("source_urls"),
                "notes": first_value("notes"),
            }
            missing = [field for field in required if not _clean(event.get(field))]
            validation_error = ""
            if not missing:
                try:
                    validate_recommendation_event(event)
                except ValueError as exc:
                    validation_error = str(exc)
            migration_status = (
                "BLOCKED_MISSING_PROVENANCE" if missing
                else "BLOCKED_INVALID_PROVENANCE" if validation_error
                else "READY_FOR_REVIEW"
            )
            output.append({
                "source_file": filename,
                "source_row": int(index) + 2,
                "bucket": bucket,
                "game_date": event["game_date"],
                "game_id": event["game_id"],
                "away_team": event["away_team"],
                "home_team": event["home_team"],
                "market": event["market"],
                "period": event["period"],
                "side": event["side"],
                "line": event["line"],
                "book": event["book"],
                "odds": event["odds"],
                "odds_format": event["odds_format"],
                "missing_fields": ";".join(missing),
                "validation_error": validation_error,
                "migration_status": migration_status,
            })
    return pd.DataFrame(output, columns=columns)

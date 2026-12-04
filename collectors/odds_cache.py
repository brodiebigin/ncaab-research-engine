"""Fresh cache for the limited free-tier odds endpoint; slate dates are filtered separately."""
from pathlib import Path
from datetime import datetime, timezone
import json
import pandas as pd


def load_same_day_odds(path: Path, now, max_age_hours: float = 4.0):
    """Load only individually timestamped quotes inside the cache freshness window.

    A fresh newest row must never make older or timestamp-invalid rows appear
    current. Provider capture time is the only freshness clock; observed_at is
    retained as provenance and cannot rescue a stale provider quote.
    """
    if not path.exists():
        return None
    try:
        if max_age_hours < 0:
            raise ValueError("max_age_hours must be non-negative")
        frame = pd.read_csv(path)
        if frame.empty or "captured_at" not in frame.columns:
            return None
        if "odds_format" not in frame.columns:
            frame["odds_format"] = "decimal"
        current = pd.Timestamp(now)
        if current.tzinfo is None:
            current = current.tz_localize("UTC")
        else:
            current = current.tz_convert("UTC")

        parsed = pd.to_datetime(
            frame["captured_at"], format="mixed", utc=True, errors="coerce"
        )
        age_hours_by_row = (current - parsed).dt.total_seconds() / 3600.0
        valid = parsed.notna() & age_hours_by_row.ge(0) & age_hours_by_row.le(max_age_hours)
        rejected_count = int((~valid).sum())
        frame = frame.loc[valid].copy()
        if frame.empty:
            return None

        # Preserve source capture timestamps exactly as supplied in the CSV;
        # the parsed values are used only for freshness validation.
        latest = parsed.loc[valid].max()
        age_hours = (current - latest).total_seconds() / 3600
        observed_at = None
        metadata_path = path.with_name("odds_meta.json")
        if metadata_path.exists():
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                raw_observed = metadata.get("observed_at_utc")
                observed = pd.to_datetime(raw_observed, utc=True, errors="coerce")
                if not pd.isna(observed):
                    observed_age = (current - observed).total_seconds() / 3600
                    if 0 <= observed_age <= max_age_hours:
                        observed_at = observed.isoformat()
            except Exception:
                observed_at = None
        return {
            "rows": frame.to_dict("records"),
            "age_hours": age_hours,
            "captured_at": latest.isoformat(),
            "observed_at": observed_at,
            "rejected_quote_count": rejected_count,
            "accepted_quote_count": int(len(frame)),
        }
    except Exception:
        return None


def load_odds_attempt(path: Path, now=None):
    """Return a recent failed request attempt; successful/expired attempts do not block refresh."""
    if not path.exists():
        return None, None
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
        attempted = pd.to_datetime(meta.get("attempted_at_utc"), utc=True, errors="coerce")
        if pd.isna(attempted):
            return None, None
        current = pd.Timestamp(now or datetime.now(timezone.utc))
        current = current.tz_localize("UTC") if current.tzinfo is None else current.tz_convert("UTC")
        age_minutes = (current - attempted).total_seconds() / 60.0
        if age_minutes < 0:
            return None, None
        status = str(meta.get("status", "")).upper()
        cooldown = 360 if status == "RATE_LIMITED" else 60 if status == "ERROR" else 0
        if cooldown and age_minutes < cooldown:
            return meta, age_minutes
        return None, age_minutes
    except Exception:
        return None, None


def save_odds_attempt(path: Path, now=None, status="OK", error=None):
    """Persist provider attempt state so repeated 429s do not consume request quota."""
    current = pd.Timestamp(now or datetime.now(timezone.utc))
    current = current.tz_localize("UTC") if current.tzinfo is None else current.tz_convert("UTC")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"attempted_at_utc": current.isoformat(), "status": str(status).upper()}
    if error:
        payload["error"] = str(error).replace("\\n", " ")[:200]
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

"""Fresh cache for the limited free-tier odds endpoint; slate dates are filtered separately."""
from pathlib import Path
import json
import pandas as pd


def load_same_day_odds(path: Path, now, max_age_hours: float = 4.0):
    if not path.exists():
        return None
    try:
        frame = pd.read_csv(path)
        if frame.empty or "captured_at" not in frame.columns:
            return None
        if "odds_format" not in frame.columns:
            frame["odds_format"] = "decimal"
        captured = pd.to_datetime(frame["captured_at"], format="mixed", utc=True, errors="coerce").dropna()
        if captured.empty:
            return None
        latest = captured.max()
        current = pd.Timestamp(now)
        if current.tzinfo is None:
            current = current.tz_localize("UTC")
        else:
            current = current.tz_convert("UTC")
        age_hours = (current - latest).total_seconds() / 3600
        if age_hours < 0 or age_hours > max_age_hours:
            return None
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
        }
    except Exception:
        return None

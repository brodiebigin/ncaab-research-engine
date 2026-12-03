"""Same-day cache for the limited free-tier odds endpoint."""
from pathlib import Path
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
        captured = pd.to_datetime(frame["captured_at"], utc=True, errors="coerce").dropna()
        if captured.empty:
            return None
        latest = captured.max()
        current = pd.Timestamp(now)
        if current.tzinfo is None:
            current = current.tz_localize("UTC")
        else:
            current = current.tz_convert("UTC")
        age_hours = (current - latest).total_seconds() / 3600
        if latest.date() != current.date() or age_hours < 0 or age_hours > max_age_hours:
            return None
        return {"rows": frame.to_dict("records"), "age_hours": age_hours, "captured_at": latest.isoformat()}
    except Exception:
        return None

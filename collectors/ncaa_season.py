"""Current-season NCAA men's D-I game-log archive using the existing free scoreboard."""
from datetime import timedelta

from .ncaa import fetch_day, normalize_scoreboard


def fetch_season_results(start_date, end_date):
    rows = []
    errors = []
    day = start_date
    while day <= end_date:
        try:
            payload = fetch_day(day.year, day.month, day.day)
            rows.extend(normalize_scoreboard(payload))
        except Exception as exc:
            errors.append(f"{day.isoformat()}: {exc}")
        day += timedelta(days=1)
    if not rows and errors:
        raise RuntimeError("NCAA season archive unavailable: " + "; ".join(errors[:3]))
    return rows, errors

"""Bart Torvik public season CSV collector; no API key required."""
from io import StringIO
import pandas as pd
from .http import get_text

BASE = "https://barttorvik.com"
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/csv,text/plain,*/*",
    "Referer": "https://barttorvik.com/",
}

def validate_ratings(frame: pd.DataFrame, minimum_rows: int = 300) -> pd.DataFrame:
    required = {"team", "adjoe", "adjde", "adjt"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Torvik ratings missing required fields: {sorted(missing)}")
    clean = frame.copy()
    clean["team"] = clean["team"].astype(str).str.strip()
    for col in ("adjoe", "adjde", "adjt"):
        clean[col] = pd.to_numeric(clean[col], errors="coerce")
    clean = clean[clean["team"].ne("") & clean["team"].ne("nan")]
    clean = clean.dropna(subset=["adjoe", "adjde", "adjt"])
    if len(clean) < minimum_rows:
        raise ValueError(f"Torvik ratings incomplete: {len(clean)} valid teams; expected at least {minimum_rows}")
    duplicates = clean["team"].str.lower().duplicated().sum()
    if duplicates:
        raise ValueError(f"Torvik ratings contain {duplicates} duplicate team names")
    return clean.reset_index(drop=True)


def fetch_ratings(season: int) -> pd.DataFrame:
    url = f"{BASE}/{season}_team_results.csv"
    raw = get_text(url, headers=BROWSER_HEADERS)
    frame = pd.read_csv(StringIO(raw))
    frame.columns = [str(c).strip().lower() for c in frame.columns]
    aliases = {
        "team": ["team", "team_name"],
        "adjoe": ["adjoe", "adj_o", "adj offense"],
        "adjde": ["adjde", "adj_d", "adj defense"],
        "adjt": ["adjt", "adj_t", "tempo"],
        "barthag": ["barthag", "win_pct"],
        "rank": ["rank", "rk"],
        "conf": ["conf", "conference"],
        "record": ["record", "rec"],
    }
    for target, choices in aliases.items():
        if target not in frame:
            found = next((c for c in choices if c in frame.columns), None)
            if found:
                frame[target] = frame[found]
    required = {"team", "adjoe", "adjde", "adjt"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Torvik CSV missing expected fields: {sorted(missing)}; got {list(frame.columns)}")
    for col in ["adjoe", "adjde", "adjt", "barthag", "rank"]:
        if col in frame:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    frame["source"] = url
    return validate_ratings(frame)

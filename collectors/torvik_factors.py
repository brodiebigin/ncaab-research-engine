"""Free public Bart Torvik team Four Factors and shooting-profile collector."""
from io import StringIO
import pandas as pd
from .http import get_text

BASE = "https://barttorvik.com"
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/csv,text/plain,*/*",
    "Referer": "https://barttorvik.com/",
}
REQUIRED = {
    "team", "efg_pct", "efg_pct_def", "ftr", "ftr_def",
    "or_pct", "dr_pct", "to_pct", "to_pct_def",
}
NUMERIC = sorted(REQUIRED - {"team"}) + ["games_played",
    "fg3_pct", "fg3_pct_def", "fg2_pct", "fg2_pct_def",
    "ft_pct", "ft_pct_def", "fg3_rate", "fg3_rate_def",
    "ast_rate", "ast_rate_def",
]


def validate_team_factors(frame: pd.DataFrame, minimum_rows: int = 300) -> pd.DataFrame:
    clean = frame.copy()
    clean.columns = [str(column).strip().lower() for column in clean.columns]
    aliases = {
        "team": ("team", "team_name"),
        "efg_pct": ("efg_pct", "e_fg_percent", "efg_o"),
        "efg_pct_def": ("efg_pct_def", "e_fg_percent_def", "efg_d"),
        "ftr": ("ftr", "ft_rate"),
        "ftr_def": ("ftr_def", "ft_rate_def", "ftrd"),
        "or_pct": ("or_pct", "orb_pct", "off_or"),
        "dr_pct": ("dr_pct", "drb_pct", "dreb_pct"),
        "to_pct": ("to_pct", "tov_pct", "off_to", "tor"),
        "to_pct_def": ("to_pct_def", "tov_pct_def", "def_to", "tord"),
        "games_played": ("games_played", "games", "gp", "g"),
    }
    for target, choices in aliases.items():
        if target not in clean:
            source = next((name for name in choices if name in clean), None)
            if source:
                clean[target] = clean[source]
    missing = REQUIRED - set(clean.columns)
    if missing:
        raise ValueError(f"Torvik Four Factors export missing fields: {sorted(missing)}; received {list(clean.columns)}")
    clean["team"] = clean["team"].astype(str).str.strip()
    for column in NUMERIC:
        if column in clean:
            clean[column] = pd.to_numeric(clean[column], errors="coerce")
    clean = clean[clean["team"].ne("") & clean["team"].ne("nan")]
    clean = clean.dropna(subset=sorted(REQUIRED - {"team"}))
    if len(clean) < minimum_rows:
        raise ValueError(f"Torvik Four Factors export incomplete: {len(clean)} valid teams; expected at least {minimum_rows}")
    if clean["team"].str.lower().duplicated().any():
        raise ValueError("Torvik Four Factors export contains duplicate team names")
    return clean.reset_index(drop=True)


def fetch_team_factors(season: int) -> pd.DataFrame:
    url = f"{BASE}/{season}_fffinal.csv"
    raw = get_text(url, headers=BROWSER_HEADERS)
    frame = pd.read_csv(StringIO(raw))
    return validate_team_factors(frame)

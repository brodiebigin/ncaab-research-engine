"""Free Bart Torvik player-season advanced stats (descriptive roster context only)."""
from io import StringIO
import pandas as pd
from .http import get_text

BASE = "https://barttorvik.com"
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/csv,text/plain,*/*",
    "Referer": "https://barttorvik.com/",
}
PLAYER_COLUMNS = [
    "player_name", "team", "conf", "games", "min_pct", "o_rtg", "usage",
    "e_fg", "ts_pct", "orb_pct", "drb_pct", "ast_pct", "to_pct", "ftm",
    "fta", "ft_pct", "two_pm", "two_pa", "two_p_pct", "three_pm",
    "three_pa", "three_p_pct", "blk_pct", "stl_pct", "ftr", "class",
    "height", "number", "porpag", "adj_oe", "pfr", "year", "player_id",
    "hometown", "rec_rank", "ast_to", "rim_made", "rim_attempts",
    "mid_made", "mid_attempts", "rim_pct", "mid_pct", "dunks_made",
    "dunks_attempts", "dunks_pct", "pick", "drtg", "adrtg", "dporpag",
    "stops", "bpm", "obpm", "dbpm", "gbpm", "minutes", "ogbpm",
    "dgbpm", "oreb", "dreb", "treb", "ast", "stl", "blk", "pts",
    "role", "threat", "recruit_date",
]
NUMERIC_FIELDS = [
    "games", "min_pct", "o_rtg", "usage", "e_fg", "ts_pct", "orb_pct",
    "drb_pct", "ast_pct", "to_pct", "ft_pct", "ftr", "porpag", "adj_oe",
    "rim_pct", "mid_pct", "dunks_pct", "drtg", "adrtg", "dporpag",
    "stops", "bpm", "obpm", "dbpm", "gbpm", "minutes", "ogbpm",
    "dgbpm", "oreb", "dreb", "treb", "ast", "stl", "blk", "pts",
]


def validate_player_stats(frame: pd.DataFrame, minimum_rows: int = 500) -> pd.DataFrame:
    clean = frame.copy()
    if "player_name" not in clean.columns:
        column_count = len(clean.columns)
        if column_count < 54 or column_count > len(PLAYER_COLUMNS):
            raise ValueError(
                f"Torvik player export has {column_count} columns; expected 54-{len(PLAYER_COLUMNS)}"
            )
        clean.columns = PLAYER_COLUMNS[:column_count]
    required = {"player_name", "team", "games", "min_pct", "usage", "o_rtg", "bpm"}
    missing = required - set(clean.columns)
    if missing:
        raise ValueError(f"Torvik player export missing fields: {sorted(missing)}")
    for column in NUMERIC_FIELDS:
        if column in clean:
            clean[column] = pd.to_numeric(clean[column], errors="coerce")
    clean["player_name"] = clean["player_name"].astype(str).str.strip()
    clean["team"] = clean["team"].astype(str).str.strip()
    clean = clean[
        clean["player_name"].ne("") & clean["player_name"].ne("nan")
        & clean["team"].ne("") & clean["team"].ne("nan")
    ]
    clean = clean.dropna(subset=["games", "min_pct", "usage", "o_rtg", "bpm"])
    if len(clean) < minimum_rows:
        raise ValueError(f"Torvik player export incomplete: {len(clean)} valid rows; expected at least {minimum_rows}")
    return clean.reset_index(drop=True)


def parse_player_stats_csv(raw: str, minimum_rows: int = 500) -> pd.DataFrame:
    """Parse the actual headerless positional CSV response, with strict width checks."""
    frame = pd.read_csv(StringIO(raw), header=None, dtype=str)
    column_count = len(frame.columns)
    if column_count != len(PLAYER_COLUMNS):
        raise ValueError(
            f"Torvik player export schema changed: {column_count} columns; "
            f"expected exactly {len(PLAYER_COLUMNS)} for the current-season 67-field layout"
        )
    frame.columns = PLAYER_COLUMNS[:column_count]
    return validate_player_stats(frame, minimum_rows=minimum_rows)


def fetch_player_stats(season: int) -> pd.DataFrame:
    url = f"{BASE}/getadvstats.php?year={season}&csv=1"
    raw = get_text(url, headers=BROWSER_HEADERS)
    return parse_player_stats_csv(raw)

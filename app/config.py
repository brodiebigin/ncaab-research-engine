from pathlib import Path
import os

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORTS = ROOT / "reports" / "generated"
TRACKER = ROOT / "tracker"

ODDS_API_KEY = os.getenv("ODDS_API_KEY", "")
CBBD_API_KEY = os.getenv("CBBD_API_KEY", "")

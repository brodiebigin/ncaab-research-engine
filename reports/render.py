from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

def _table(rows):
    if not rows:
        return "_No verified rows available._"
    return pd.DataFrame(rows).to_markdown(index=False)

def render_report(path: Path, games, odds, projections, evaluations, splits, whales, status):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [
        "# NCAA Division I Men's Basketball — Research Report", "",
        f"Generated: {now}", "",
        "> This is a research aid, not a guarantee. Missing or stale inputs are never imputed as facts.", "",
        "## Data health", _table(status), "",
        "## Slate / odds coverage", f"- Games with odds: {len(games)}", f"- Normalized price rows: {len(odds)}", "",
        "## Independent projections", _table(projections), "",
        "## Positive-EV candidates (baseline model)", _table([x for x in evaluations if x.get("classification") == "candidate"]), "",
        "## Other evaluated markets", _table([x for x in evaluations if x.get("classification") != "candidate"]), "",
        "## Betting splits (public bet share vs money share)", _table(splits), "",
        "## Whale / large-wager watch", _table(whales), "",
        "## Interpretation rules",
        "- A split showing money share above ticket share is a divergence, not proof of a professional wager.",
        "- A true large-wager flag requires a source that reports actual wager size, timestamp, market and selection.",
        "- No official card is issued when odds, model coverage, freshness or availability checks are insufficient.",
        "- Baseline probabilities are not yet backtested/calibrated; treat all EV candidates as research-only until validation.",
        ""
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")

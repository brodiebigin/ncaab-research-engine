from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

def _table(rows):
    if not rows:
        return "_No verified rows available._"
    return pd.DataFrame(rows).to_markdown(index=False)

def render_report(path: Path, games, odds, projections, evaluations, splits, divergence, whales, movement, status, performance):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts = [
        "# NCAA Division I Men's Basketball — Research Report", "",
        f"Generated: {now}", "",
        "> Research output only. This baseline is not yet calibrated or backtested; do not treat model EV as a verified edge.", "",
        "## Data health", _table(status), "",
        "## Full-slate coverage", f"- NCAA schedule rows projected: {len(projections)}",
        f"- Games returned by odds provider: {len(games)}", f"- Normalized sportsbook price rows: {len(odds)}", "",
        "## Independent matchup projections", _table(projections), "",
        "## Performance tracker (separate buckets)", _table(performance), "",
        "## Market movement since previous engine snapshot", _table(movement), "",
        "## Positive-EV research candidates (NOT official picks)", _table([x for x in evaluations if x.get("classification") == "research candidate"]), "",
        "## Other evaluated markets", _table([x for x in evaluations if x.get("classification") != "research candidate"]), "",
        "## Public betting splits", _table(splits), "",
        "## Money-share divergence watch (not verified whale action)", _table(divergence), "",
        "## Actual large-wager records", _table(whales), "",
        "## Availability / injuries",
        "No validated NCAAB injury/availability feed is connected. Do not assume players are available; verify before staking.", "",
        "## Official betting card",
        "**No official recommendations are issued by this uncalibrated starter model.** Candidates require backtesting, price/freshness checks, and availability review first.", "",
        "## Signal interpretation",
        "- Money share above ticket share is an aggregate divergence, not proof of a professional bettor or large individual wager.",
        "- A confirmed large-wager record requires an actual wager-size record with source, amount, time, market and selection.",
        "- Movement here is only the change between engine snapshots, not a true opener-to-current history.",
        "- Missing markets and missing injury reports are never guessed.", ""
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")

"""Persist snapshots and calculate observed changes between engine runs."""
from pathlib import Path
import pandas as pd

KEYS = ["game_id", "book", "period", "market", "side"]

def append_and_compare(current_rows, history_path: Path, observed_at: str):
    current = pd.DataFrame(current_rows)
    if current.empty:
        return [], []
    current["observed_at"] = observed_at
    if history_path.exists():
        try:
            old = pd.read_csv(history_path)
        except Exception:
            old = pd.DataFrame()
    else:
        old = pd.DataFrame()
    changes = []
    if not old.empty and all(k in old for k in KEYS):
        old = old.sort_values("observed_at").drop_duplicates(KEYS, keep="last")
        merged = current.merge(old[KEYS + [c for c in ("line","odds","observed_at") if c in old.columns]],
                               on=KEYS, how="left", suffixes=("_now","_prior"))
        for r in merged.to_dict("records"):
            if pd.isna(r.get("odds_prior")):
                continue
            changes.append({
                **{k:r.get(k) for k in KEYS},
                "line_previous":r.get("line_prior"), "line_current":r.get("line_now"),
                "odds_previous":r.get("odds_prior"), "odds_current":r.get("odds_now"),
                "observed_at_previous":r.get("observed_at_prior"),
                "observed_at_current":observed_at,
                "line_change": (float(r["line_now"])-float(r["line_prior"])) if pd.notna(r.get("line_now")) and pd.notna(r.get("line_prior")) else None,
                "source":"Engine snapshots; not opening-line history",
            })
    combined = pd.concat([old, current], ignore_index=True) if not old.empty else current
    combined.to_csv(history_path, index=False)
    return changes, combined.to_dict("records")

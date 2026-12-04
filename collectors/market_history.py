"""Persist snapshots and calculate observed changes between engine runs."""
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

KEYS = ["game_id", "book", "period", "market", "side"]


def _has_value(value):
    if value is None or pd.isna(value):
        return False
    return str(value).strip().lower() not in ("", "nan", "none", "nat")


def _normalized_join_key(series, key):
    values = series.astype("string").str.strip()
    if key == "game_id":
        # CSV history may infer numeric IDs while a live provider returns strings.
        # Normalize integer-valued floats without changing meaningful leading zeros.
        values = values.str.replace(r"^(-?\\d+)\\.0+$", r"\\1", regex=True)
        return values
    return values.str.casefold()


def _minutes_between(previous, current):
    try:
        a = datetime.fromisoformat(str(previous).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(current).replace("Z", "+00:00"))
        if a.tzinfo is None:
            a = a.replace(tzinfo=timezone.utc)
        if b.tzinfo is None:
            b = b.replace(tzinfo=timezone.utc)
        return round((b - a).total_seconds() / 60.0, 2)
    except (TypeError, ValueError, OverflowError):
        return None


def append_and_compare(current_rows, history_path: Path, observed_at: str):
    current = pd.DataFrame(current_rows)
    if current.empty:
        return [], []
    current["observed_at"] = observed_at
    if history_path.exists():
        try:
            old = pd.read_csv(history_path, dtype={"game_id": "string"})
        except Exception:
            old = pd.DataFrame()
    else:
        old = pd.DataFrame()
    changes = []
    if not old.empty and all(k in old for k in KEYS):
        old = old.sort_values("observed_at").drop_duplicates(KEYS, keep="last")
        compare_columns = [c for c in ("line", "odds", "odds_format", "captured_at", "observed_at") if c in old.columns]
        match_keys = [f"__join_{key}" for key in KEYS]
        current_match = current.copy()
        old_match = old.copy()
        for key, match_key in zip(KEYS, match_keys):
            current_match[match_key] = _normalized_join_key(current_match[key], key)
            old_match[match_key] = _normalized_join_key(old_match[key], key)
        merged = current_match.merge(
            old_match[match_keys + compare_columns],
            on=match_keys, how="left", suffixes=("_now", "_prior"),
        )
        for r in merged.to_dict("records"):
            if pd.isna(r.get("odds_prior")) and pd.isna(r.get("line_prior")):
                continue
            line_change = (
                float(r["line_now"]) - float(r["line_prior"])
                if pd.notna(r.get("line_now")) and pd.notna(r.get("line_prior")) else None
            )
            odds_change = None
            if (pd.notna(r.get("odds_now")) and pd.notna(r.get("odds_prior"))
                    and str(r.get("odds_format_now", "decimal")).lower()
                    == str(r.get("odds_format_prior", "decimal")).lower()):
                odds_change = float(r["odds_now"]) - float(r["odds_prior"])
            previous_observed = r.get("observed_at_prior")
            elapsed = _minutes_between(previous_observed, observed_at)
            changes.append({
                **{k: r.get(k) for k in KEYS},
                "line_previous": r.get("line_prior"), "line_current": r.get("line_now"),
                "odds_previous": r.get("odds_prior"), "odds_current": r.get("odds_now"),
                "odds_change_same_format": odds_change,
                "odds_format": r.get("odds_format_now", r.get("odds_format_prior")),
                "observed_at_previous": previous_observed,
                "observed_at_current": observed_at,
                "elapsed_minutes": elapsed,
                "source_captured_at_previous": r.get("captured_at_prior"),
                "source_captured_at_current": r.get("captured_at_now"),
                "source_timestamp_basis": (
                    "PROVIDER_CAPTURE_TIMESTAMPS_PRESENT"
                    if _has_value(r.get("captured_at_prior")) and _has_value(r.get("captured_at_now"))
                    else "ENGINE_OBSERVATION_TIMESTAMPS_ONLY"
                ),
                "line_change": line_change,
                "source": "Engine snapshots; not opening-line history",
                "interpretation": "Observed same-book snapshot change; not proof of steam, sharp action, or causality",
            })
    combined = pd.concat([old, current], ignore_index=True) if not old.empty else current
    combined.to_csv(history_path, index=False)
    return changes, combined.to_dict("records")

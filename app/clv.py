"""Best-available pre-tip CLV proxy from free-tier odds snapshots.

This is not a true sportsbook closing line unless a snapshot was captured at
the actual close. It records the latest available pre-tip snapshot and labels
the timestamp so the limitation remains visible.
"""
from datetime import datetime, timezone
from pathlib import Path
import math
import pandas as pd

from models.projection import _norm_team
from .config import DATA, TRACKER


def _finite_float(value):
    """Parse a finite numeric value; malformed feed values are unavailable."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _parse_datetime(value):
    if value is None or pd.isna(value):
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _local_date(value):
    raw = str(value).strip()
    # Date-only tracker fields are already local calendar dates, not UTC instants.
    if len(raw) == 10 and raw[4:5] == "-" and raw[7:8] == "-":
        return raw
    try:
        return datetime.strptime(raw, "%m/%d/%Y").date().isoformat()
    except (TypeError, ValueError):
        pass
    dt = _parse_datetime(value)
    if dt is not None:
        from zoneinfo import ZoneInfo
        return dt.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    try:
        return datetime.strptime(raw, "%m/%d/%Y").date().isoformat()
    except (TypeError, ValueError):
        try:
            return datetime.fromisoformat(str(value)).date().isoformat()
        except (TypeError, ValueError):
            return ""


def _snapshot_odds_format(row):
    """Resolve legacy quote format only when its source makes it unambiguous."""
    value = str(row.get("odds_format") or "").strip().lower()
    if value in ("american", "decimal"):
        return value
    source = str(row.get("source") or "").strip().lower()
    if source == "hoopsapi":
        # Historical odds_history.csv predates odds_format and stores HoopsAPI decimal prices.
        return "decimal"
    return "unknown"


def _implied_probability(odds, odds_format):
    price = _finite_float(odds)
    if price is None:
        return None
    fmt = str(odds_format).strip().lower()
    if fmt == "decimal":
        return 1.0 / price if price > 1.0 else None
    if fmt == "american":
        if price == 0 or abs(price) < 100:
            return None
        if price < 0:
            return abs(price) / (abs(price) + 100.0)
        return 100.0 / (price + 100.0)
    return None


def _ticket_selected_line(row):
    line = _finite_float(row.get("line"))
    if line is None:
        return None
    if str(row.get("market", "")).lower() in ("spread", "handicap"):
        convention = str(row.get("line_convention", "selected_side")).lower()
        if convention in ("home_handicap", "home_line", "market_home") and str(row.get("side", "")).lower() == "away":
            return -line
    return line


def _oriented_snapshot(snapshot, ticket):
    row = dict(snapshot)
    ticket_home = _norm_team(ticket.get("home_team", ""))
    ticket_away = _norm_team(ticket.get("away_team", ""))
    snap_home = _norm_team(row.get("home_team", ""))
    snap_away = _norm_team(row.get("away_team", ""))
    if snap_home == ticket_home and snap_away == ticket_away:
        reverse = False
    elif snap_home == ticket_away and snap_away == ticket_home:
        reverse = True
    else:
        return None

    market = str(row.get("market", "")).lower()
    side = str(row.get("side", "")).lower()
    if reverse:
        if market in ("spread", "handicap", "moneyline", "ml") and side in ("home", "away"):
            side = "away" if side == "home" else "home"
        if market == "team_total_home":
            market = "team_total_away"
        elif market == "team_total_away":
            market = "team_total_home"
        if market in ("spread", "handicap"):
            convention = str(row.get("line_convention", "home_handicap")).lower()
            if convention not in ("selected_side",):
                line = _finite_float(row.get("line"))
                if line is None:
                    return None
                row["line"] = -line
    row["market"] = "spread" if market == "handicap" else "moneyline" if market == "ml" else market
    row["side"] = side
    if row["market"] == "spread":
        convention = str(row.get("line_convention", "home_handicap")).lower()
        if convention not in ("selected_side",):
            raw_line = _finite_float(row.get("line"))
            if raw_line is None:
                return None
            row["line"] = raw_line if side == "home" else -raw_line
            row["line_convention"] = "selected_side"
    return row


def _latest_closing_snapshot(ticket, history, now_utc):
    if history.empty:
        return None
    ticket_date = _local_date(ticket.get("date", ""))
    home, away = _norm_team(ticket.get("home_team", "")), _norm_team(ticket.get("away_team", ""))
    if not home or not away:
        return None
    market = str(ticket.get("market", "")).lower()
    market = "spread" if market == "handicap" else "moneyline" if market == "ml" else market
    period = str(ticket.get("period", "ft")).lower()
    book = str(ticket.get("book", "")).strip().lower()

    candidates = []
    for source in history.to_dict("records"):
        if _local_date(source.get("date", "")) != ticket_date:
            continue
        start_utc = _parse_datetime(source.get("date"))
        observed = _parse_datetime(source.get("observed_at") or source.get("captured_at"))
        if start_utc is None or observed is None or observed >= start_utc or now_utc < start_utc:
            continue
        row = _oriented_snapshot(source, ticket)
        if row is None:
            continue
        if str(row.get("market", "")).lower() != market:
            continue
        if str(row.get("period", "ft")).lower() != period:
            continue
        if str(row.get("side", "")).lower() != str(ticket.get("side", "")).lower():
            continue
        if book and str(row.get("book", "")).strip().lower() != book:
            continue
        row["_observed"] = observed
        row["_start"] = start_utc
        candidates.append(row)

    if not candidates and book:
        # If the selected sportsbook has no captured snapshot, fall back to a
        # cross-book consensus rather than silently reporting no CLV at all.
        ticket_without_book = dict(ticket)
        ticket_without_book["book"] = ""
        return _latest_closing_snapshot(ticket_without_book, history, now_utc)
    if not candidates:
        return None

    latest_by_book = {}
    for row in candidates:
        key = str(row.get("book", "")).lower()
        if key not in latest_by_book or row["_observed"] > latest_by_book[key]["_observed"]:
            latest_by_book[key] = row
    selected = list(latest_by_book.values())
    lines = [
        line for row in selected
        if (line := _finite_float(row.get("line"))) is not None
    ]
    valid_prices = []
    for row in selected:
        odds_format = _snapshot_odds_format(row)
        price = _finite_float(row.get("odds"))
        if price is not None and odds_format in ("american", "decimal"):
            valid_prices.append((price, odds_format))
    implied_prices = [
        probability for price, odds_format in valid_prices
        if (probability := _implied_probability(price, odds_format)) is not None
    ]
    formats = {odds_format for _, odds_format in valid_prices}
    # Raw prices are comparable only within one odds format. Cross-book CLV
    # uses the median implied probability, which is format-independent.
    homogeneous_price = (
        float(pd.Series([price for price, _ in valid_prices]).median())
        if valid_prices and len(formats) == 1 else None
    )
    return {
        "closing_line": float(pd.Series(lines).median()) if lines else None,
        "closing_odds": homogeneous_price,
        "closing_odds_format": next(iter(formats)) if len(formats) == 1 else ("MIXED" if formats else None),
        "closing_implied_probability": float(pd.Series(implied_prices).median()) if implied_prices else None,
        "closing_snapshot_at": max(row["_observed"] for row in selected).isoformat(),
        "closing_book": str(ticket.get("book") or "cross-book median"),
        "game_start_utc": selected[0]["_start"].isoformat(),
    }


def update_clv_file(path: Path, history_path: Path, now_utc=None):
    if not path.exists() or not history_path.exists():
        return 0
    tickets = pd.read_csv(path)
    history = pd.read_csv(history_path)
    if tickets.empty or history.empty:
        return 0
    now_utc = now_utc or datetime.now(timezone.utc)
    for col in ("closing_line", "closing_odds", "closing_odds_format", "closing_implied_probability", "closing_snapshot_at", "closing_book", "clv", "clv_type"):
        if col not in tickets.columns:
            tickets[col] = pd.NA

    updates = 0
    for idx, ticket in tickets.iterrows():
        if pd.notna(ticket.get("closing_snapshot_at")) and str(ticket.get("closing_snapshot_at")).strip():
            continue
        snapshot = _latest_closing_snapshot(ticket.to_dict(), history, now_utc)
        if snapshot is None:
            continue
        market = str(ticket.get("market", "")).lower()
        side = str(ticket.get("side", "")).lower()
        clv = None
        clv_type = None
        if market in ("spread", "handicap", "total", "over_under", "ou", "team_total_home", "team_total_away"):
            bet_line = _ticket_selected_line(ticket.to_dict())
            close_line = snapshot["closing_line"]
            if bet_line is None or close_line is None:
                continue
            if market in ("spread", "handicap"):
                clv, clv_type = bet_line - close_line, "points"
            elif side == "over":
                clv, clv_type = close_line - bet_line, "points"
            elif side == "under":
                clv, clv_type = bet_line - close_line, "points"
        elif market in ("moneyline", "ml"):
            if snapshot["closing_implied_probability"] is None:
                continue
            ticket_prob = _implied_probability(ticket.get("odds"), ticket.get("odds_format", "american"))
            close_prob = snapshot["closing_implied_probability"]
            if ticket_prob is not None and close_prob is not None:
                clv, clv_type = close_prob - ticket_prob, "raw_implied_probability"
        if clv is None:
            continue
        for col, value in snapshot.items():
            if col in tickets.columns:
                tickets.at[idx, col] = value
        tickets.at[idx, "clv"] = round(float(clv), 6)
        tickets.at[idx, "clv_type"] = clv_type
        updates += 1

    if updates:
        tickets.to_csv(path, index=False)
    return updates


def update_ticket_leg_clv_file(path: Path, history_path: Path, now_utc=None):
    """Track line CLV per user-ticket leg while preserving one ticket-level record."""
    if not path.exists() or not history_path.exists():
        return 0
    tickets = pd.read_csv(path)
    history = pd.read_csv(history_path)
    if tickets.empty or history.empty:
        return 0
    now_utc = now_utc or datetime.now(timezone.utc)
    columns = (
        "closing_line", "closing_odds", "closing_odds_format",
        "closing_implied_probability", "closing_snapshot_at", "closing_book",
        "clv", "clv_type",
    )
    for leg_number in range(1, 5):
        for column in columns:
            name = f"leg{leg_number}_{column}"
            if name not in tickets.columns:
                tickets[name] = pd.NA

    updates = 0
    for idx, row in tickets.iterrows():
        for leg_number in range(1, 5):
            game_id = row.get(f"leg{leg_number}_game_id")
            if pd.isna(game_id) or not str(game_id).strip():
                continue
            if pd.notna(row.get(f"leg{leg_number}_closing_snapshot_at")):
                continue
            leg = {
                "date": row.get("date"),
                "home_team": row.get(f"leg{leg_number}_home_team"),
                "away_team": row.get(f"leg{leg_number}_away_team"),
                "market": row.get(f"leg{leg_number}_market"),
                "period": row.get(f"leg{leg_number}_period", "ft"),
                "side": row.get(f"leg{leg_number}_side"),
                "line": row.get(f"leg{leg_number}_line"),
                "line_convention": row.get(f"leg{leg_number}_line_convention", "selected_side"),
                "book": row.get(f"leg{leg_number}_book", ""),
                "odds": row.get(f"leg{leg_number}_odds"),
                "odds_format": row.get(f"leg{leg_number}_odds_format", "american"),
            }
            snapshot = _latest_closing_snapshot(leg, history, now_utc)
            if snapshot is None:
                continue
            market = str(leg.get("market") or "").lower()
            side = str(leg.get("side") or "").lower()
            clv = None
            clv_type = None
            if market in ("spread", "handicap", "total", "over_under", "ou", "team_total_home", "team_total_away"):
                bet_line = _ticket_selected_line(leg)
                if snapshot["closing_line"] is not None and bet_line is not None:
                    close_line = snapshot["closing_line"]
                    if market in ("spread", "handicap"):
                        clv, clv_type = bet_line - close_line, "points"
                    elif side == "over":
                        clv, clv_type = close_line - bet_line, "points"
                    elif side == "under":
                        clv, clv_type = bet_line - close_line, "points"
            elif market in ("moneyline", "ml"):
                if snapshot["closing_implied_probability"] is not None and pd.notna(leg.get("odds")):
                    ticket_prob = _implied_probability(leg.get("odds"), leg.get("odds_format", "american"))
                    if ticket_prob is not None:
                        clv = snapshot["closing_implied_probability"] - ticket_prob
                        clv_type = "raw_implied_probability"
            for key, value in snapshot.items():
                column = f"leg{leg_number}_{key}"
                if column in tickets.columns:
                    tickets.at[idx, column] = value
            if clv is not None:
                tickets.at[idx, f"leg{leg_number}_clv"] = round(float(clv), 6)
                tickets.at[idx, f"leg{leg_number}_clv_type"] = clv_type
            updates += 1
    if updates:
        tickets.to_csv(path, index=False)
    return updates


def update_clv_all(now_utc=None):
    history_path = DATA / "odds_history.csv"
    total = 0
    for name in ("official_picks.csv", "b_tier_picks.csv", "user_placed_bets.csv"):
        total += update_clv_file(TRACKER / name, history_path, now_utc)
    total += update_ticket_leg_clv_file(TRACKER / "user_placed_tickets.csv", history_path, now_utc)
    return total
    history_path = DATA / "odds_history.csv"
    total = 0
    for name in ("official_picks.csv", "b_tier_picks.csv", "user_placed_bets.csv"):
        total += update_clv_file(TRACKER / name, history_path, now_utc)
    return total

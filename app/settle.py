"""Settle tracked wagers only when the NCAA schedule provides final scores."""
from pathlib import Path
import math
import pandas as pd
from models.projection import _norm_team
from .config import DATA, TRACKER

def _game_key(value):
    if pd.isna(value):
        return ""
    text = str(value).strip()
    try:
        number = float(text)
        if number.is_integer():
            return str(int(number))
    except (TypeError, ValueError):
        pass
    return text


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _profit(units, odds, result, odds_format="american"):
    stake = _finite_number(units)
    if stake is None or stake < 0:
        raise ValueError("Stake units must be finite and nonnegative")
    outcome = str(result).lower()
    if outcome == "push":
        return 0.0
    if outcome == "loss":
        return -stake
    if outcome != "win":
        raise ValueError("Result must be win, loss, or push")
    price = _finite_number(odds)
    if price is None:
        raise ValueError("Odds must be finite")
    fmt = str(odds_format).strip().lower()
    if fmt == "decimal":
        if price <= 1.0:
            raise ValueError("Decimal odds must be greater than 1.0")
        return stake * (price - 1.0)
    if fmt == "american":
        if price == 0 or abs(price) < 100:
            raise ValueError("American odds must be nonzero and at least 100 in absolute value")
        return stake * (100/abs(price) if price < 0 else price/100)
    raise ValueError("Odds format must be american or decimal")

def _valid_final_score(score):
    try:
        home = float(score["home_score"])
        away = float(score["away_score"])
    except (KeyError, TypeError, ValueError):
        return False
    return math.isfinite(home) and math.isfinite(away) and home > 0 and away > 0


def _settle(row, score):
    market = str(row.get("market", "")).lower()
    side = str(row.get("side", "")).lower()
    home, away = float(score["home_score"]), float(score["away_score"])
    line_raw = row.get("line")
    line = None if line_raw is None or pd.isna(line_raw) else _finite_number(line_raw)
    if line_raw is not None and not pd.isna(line_raw) and line is None:
        return None
    margin = home-away
    if market in ("moneyline", "ml"):
        won = (margin > 0 and side == "home") or (margin < 0 and side == "away")
        result = "push" if margin == 0 else ("win" if won else "loss")
    elif market in ("spread", "handicap"):
        if line is None or side not in ("home", "away"):
            return None
        line_convention = str(row.get("line_convention", "selected_side")).lower()
        if line_convention in ("home_handicap", "home_line", "market_home"):
            home_result = margin + line
            result = "push" if home_result == 0 else ("win" if (home_result > 0 and side == "home") or (home_result < 0 and side == "away") else "loss")
        else:
            if side == "home":
                selected_result = margin + line
            elif side == "away":
                selected_result = -margin + line
            else:
                return None
            result = "push" if selected_result == 0 else ("win" if selected_result > 0 else "loss")
    elif market in ("total", "over_under", "ou"):
        if line is None or side not in ("over", "under"):
            return None
        total = home+away
        result = "push" if total == line else ("win" if (total > line and side == "over") or (total < line and side == "under") else "loss")
    elif market in ("team_total_home", "team_total_away"):
        if line is None or side not in ("over", "under"):
            return None
        team_score = home if market == "team_total_home" else away
        result = "push" if team_score == line else ("win" if (team_score > line and side == "over") or (team_score < line and side == "under") else "loss")
    else:
        return None
    return result

def settle_file(path: Path, scores: dict, scores_by_pair: dict | None = None, default_units: float = 0.0):
    if not path.exists():
        return []
    df = pd.read_csv(path)
    if df.empty or "result" not in df:
        return []
    updates = []
    for idx, row in df.iterrows():
        if str(row.get("result", "")).lower() not in ("", "nan", "pending"):
            continue
        game_id = _game_key(row.get("game_id", ""))
        score = scores.get(game_id)
        if not score and scores_by_pair:
            home_name = _norm_team(row.get("home_team", ""))
            away_name = _norm_team(row.get("away_team", ""))
            if home_name and away_name:
                score = scores_by_pair.get((home_name, away_name))
                if score is None:
                    reverse = scores_by_pair.get((away_name, home_name))
                    if reverse is not None:
                        score = {"home_score": reverse["away_score"], "away_score": reverse["home_score"]}
        if not score or not _valid_final_score(score):
            continue
        result = _settle(row.to_dict(), score)
        if not result:
            continue
        units = row.get("stake_units", default_units)
        if pd.isna(units):
            units = default_units
        if path.name == "b_tier_picks.csv" and str(row.get("placed_by_user", "")).lower() not in ("true","1","yes"):
            units = 0.0
        odds = row.get("odds", -110)
        odds_format = row.get("odds_format", "american")
        profit = None
        if pd.notna(odds):
            try:
                profit = round(_profit(units, odds, result, odds_format), 4)
            except (TypeError, ValueError, OverflowError, ZeroDivisionError):
                # Keep the verified outcome; leave unverifiable profit unknown.
                profit = None
        df.at[idx, "result"] = result
        df.at[idx, "profit_units"] = profit if profit is not None else pd.NA
        updates.append({"file":path.name,"game_id":game_id,"result":result,"profit_units":profit})
    if updates:
        df.to_csv(path, index=False)
    return updates

def settle_ticket_file(path: Path, scores: dict, scores_by_pair: dict | None = None):
    """Settle multi-leg user tickets as tickets, never count parlay legs as separate bets."""
    if not path.exists():
        return []
    df = pd.read_csv(path)
    if df.empty or "result" not in df:
        return []
    updates = []
    for idx, row in df.iterrows():
        current = str(row.get("result", "")).strip().lower()
        if current not in ("", "nan", "pending"):
            continue
        leg_results = []
        all_resolved = True
        for leg_number in range(1, 5):
            game_id = _game_key(row.get(f"leg{leg_number}_game_id", ""))
            if not game_id:
                continue
            score = scores.get(game_id)
            if not score and scores_by_pair:
                home_name = _norm_team(row.get(f"leg{leg_number}_home_team", ""))
                away_name = _norm_team(row.get(f"leg{leg_number}_away_team", ""))
                if home_name and away_name:
                    score = scores_by_pair.get((home_name, away_name))
                    if score is None:
                        reverse = scores_by_pair.get((away_name, home_name))
                        if reverse is not None:
                            score = {"home_score": reverse["away_score"], "away_score": reverse["home_score"]}
            if not score or not _valid_final_score(score):
                all_resolved = False
                break
            leg = {
                "market": row.get(f"leg{leg_number}_market"),
                "side": row.get(f"leg{leg_number}_side"),
                "line": row.get(f"leg{leg_number}_line"),
                "line_convention": row.get(f"leg{leg_number}_line_convention", "selected_side"),
            }
            result = _settle(leg, score)
            if result is None:
                all_resolved = False
                break
            leg_results.append((leg_number, result))
        if not all_resolved or not leg_results:
            continue
        outcomes = [result for _, result in leg_results]
        ticket_result = (
            "loss" if "loss" in outcomes
            else "win" if "win" in outcomes
            else "push"
        )
        df.at[idx, "result"] = ticket_result
        df.at[idx, "leg_results"] = "|".join(f"leg{number}:{result}" for number, result in leg_results)
        stake = row.get("stake_units")
        price = row.get("ticket_odds")
        odds_format = row.get("odds_format", "american")
        profit = None
        if pd.notna(stake) and pd.notna(price):
            try:
                profit = round(_profit(stake, price, ticket_result, odds_format), 4)
            except (TypeError, ValueError, OverflowError, ZeroDivisionError):
                # Ticket result is valid even when stake/price metadata cannot support ROI.
                profit = None
            df.at[idx, "profit_units"] = profit if profit is not None else pd.NA
        updates.append({
            "file": path.name,
            "ticket_id": row.get("ticket_id"),
            "result": ticket_result,
            "leg_results": df.at[idx, "leg_results"],
            "profit_units": profit,
        })
    if updates:
        df.to_csv(path, index=False)
    return updates


def settle_all():
    schedule = DATA / "schedule_history.csv"
    if not schedule.exists():
        schedule = DATA / "schedule.csv"
    if not schedule.exists():
        return []
    games = pd.read_csv(schedule)
    scores = {}
    for g in games.to_dict("records"):
        status = str(g.get("status", "")).lower()
        if "final" not in status:
            continue
        score = {"home_score":g.get("home_score"),"away_score":g.get("away_score")}
        if not _valid_final_score(score):
            continue
        keys = [_game_key(g.get("game_id"))]
        aliases = g.get("alternate_game_ids", "")
        if pd.notna(aliases):
            keys.extend(_game_key(value) for value in str(aliases).split(";") if value.strip())
        for key in keys:
            if key:
                scores[key] = score
    # Odds-provider game IDs differ from NCAA IDs. Build a conservative
    # fallback by normalized, directed matchup; ambiguous repeat matchups are
    # excluded rather than guessed.
    pair_candidates = {}
    for g in games.to_dict("records"):
        status = str(g.get("status", "")).lower()
        if "final" not in status:
            continue
        score = {"home_score":g.get("home_score"),"away_score":g.get("away_score")}
        if not _valid_final_score(score):
            continue
        home_name, away_name = _norm_team(g.get("home_team", "")), _norm_team(g.get("away_team", ""))
        if home_name and away_name:
            pair_candidates.setdefault((home_name, away_name), []).append({
                "home_score": float(g["home_score"]), "away_score": float(g["away_score"])
            })
    scores_by_pair = {pair: values[0] for pair, values in pair_candidates.items() if len(values) == 1}
    results = []
    for name in ("official_picks.csv","b_tier_picks.csv","user_placed_bets.csv"):
        results.extend(settle_file(TRACKER / name, scores, scores_by_pair))
    results.extend(settle_ticket_file(TRACKER / "user_placed_tickets.csv", scores, scores_by_pair))
    # Keep the immutable recommendation ledger in sync with verified final scores.
    from .recommendation_settlement import settle_recommendation_ledger
    results.extend(settle_recommendation_ledger(TRACKER / "recommendation_events.csv", scores, scores_by_pair))
    return results

def performance_summary():
    summaries = []
    for name, bucket in (("official_picks.csv","Official"),("b_tier_picks.csv","B-tier"),("user_placed_bets.csv","User-placed")):
        path = TRACKER / name
        if not path.exists():
            continue
        df = pd.read_csv(path)
        if df.empty or "result" not in df:
            continue
        settled = df[df["result"].astype(str).str.lower().isin(["win","loss","push"])]
        wins = int((settled["result"].astype(str).str.lower()=="win").sum())
        losses = int((settled["result"].astype(str).str.lower()=="loss").sum())
        pushes = int((settled["result"].astype(str).str.lower()=="push").sum())
        profit_values = pd.to_numeric(settled.get("profit_units", pd.Series(dtype=float)), errors="coerce").dropna()
        profit = (
            float(profit_values.sum())
            if len(settled) and len(profit_values) == len(settled) else None
        )
        if bucket == "B-tier" and "placed_by_user" in settled:
            placed = settled[settled["placed_by_user"].astype(str).str.lower().isin(["true","1","yes"])]
            placed_profit = pd.to_numeric(placed.get("profit_units", pd.Series(dtype=float)), errors="coerce").dropna()
            # Unplaced B-tier is explicitly zero official units. If any placed
            # result lacks a verified profit, the bucket net is unknown, not partial.
            profit = (
                float(placed_profit.sum()) if len(placed) and len(placed_profit) == len(placed)
                else 0.0 if placed.empty else None
            )
        summaries.append({"bucket":bucket,"wins":wins,"losses":losses,"pushes":pushes,
                          "net_units":round(profit,4) if profit is not None else None})
    tickets_path = TRACKER / "user_placed_tickets.csv"
    if tickets_path.exists():
        tickets = pd.read_csv(tickets_path)
        if not tickets.empty and "result" in tickets:
            settled = tickets[tickets["result"].astype(str).str.lower().isin(["win", "loss", "push"])]
            wins = int((settled["result"].astype(str).str.lower() == "win").sum())
            losses = int((settled["result"].astype(str).str.lower() == "loss").sum())
            pushes = int((settled["result"].astype(str).str.lower() == "push").sum())
            profits = pd.to_numeric(settled.get("profit_units", pd.Series(dtype=float)), errors="coerce").dropna()
            complete_profit = len(settled) > 0 and len(profits) == len(settled)
            summaries.append({
                "bucket": "User-placed tickets",
                "wins": wins, "losses": losses, "pushes": pushes,
                "net_units": round(float(profits.sum()), 4) if complete_profit else None,
                "notes": "Ticket outcomes are counted once per ticket; net units remain unknown when stake or combined ticket odds were not supplied.",
            })
    return summaries

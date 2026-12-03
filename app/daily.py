"""Daily orchestration. Optional provider feeds are explicit and never fabricated."""
from datetime import datetime, timezone
from pathlib import Path
import json
import os
import pandas as pd

from .config import DATA, REPORTS
from collectors.torvik import fetch_ratings
from collectors.hoopsapi import fetch_games, normalize_odds
from collectors.playbook import fetch_splits, fetch_large_wagers
from collectors.ncaa import fetch_month, normalize_month
from collectors.market_history import append_and_compare
from models.projection import build_team_lookup, project_game, grade_market_rows
from reports.render import render_report
from .settle import settle_all, performance_summary

def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")

def save_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)

def unwrap_splits(rows):
    normalized = []
    for game in rows:
        base = {"game_id": game.get("gameId"), "date": game.get("startTime"),
                "home_team": game.get("homeTeamName"), "away_team": game.get("awayTeamName"),
                "source": "Playbook API"}
        for market, values in (game.get("splits") or {}).items():
            bets, money = values.get("bets") or {}, values.get("money") or {}
            for side in set(bets) | set(money):
                ticket, cash = bets.get(side + "Percent"), money.get(side + "Percent")
                gap = (cash-ticket) if cash is not None and ticket is not None else None
                normalized.append({
                    **base, "market": market, "side": side, "ticket_pct": ticket,
                    "money_pct": cash, "money_minus_ticket_pct": gap,
                    "books_used": (values.get("source") or {}).get("booksUsed"),
                    "signal_type": "aggregate money/ticket divergence" if gap is not None and gap >= 15 else "public split",
                    "whale_confirmed": False,
                })
    return normalized

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    season = now.year + (1 if now.month >= 7 else 0)
    status, projections, evaluations = [], [], []
    schedule_rows, odds_rows, split_rows, whale_rows, movement = [], [], [], [], []

    try:
        ratings = fetch_ratings(season)
        ratings.to_csv(DATA / "team_stats.csv", index=False)
        lookup = build_team_lookup(ratings)
        status.append({"feed":"Bart Torvik ratings","status":"OK","rows":len(ratings),"detail":f"season {season}; public adjusted efficiency CSV"})
    except Exception as exc:
        lookup = {}
        status.append({"feed":"Bart Torvik ratings","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    try:
        payload = fetch_month(now.year, now.month)
        save_json(DATA / "raw" / "ncaa_schedule.json", payload)
        schedule_rows = normalize_month(payload)
        today = now.date().isoformat()
        todays = [g for g in schedule_rows if str(g.get("date") or "").startswith(today)]
        schedule_rows = todays or schedule_rows
        save_csv(DATA / "schedule.csv", schedule_rows)
        status.append({"feed":"NCAA D-I schedule","status":"OK" if schedule_rows else "CHECK","rows":len(schedule_rows),"detail":"NCAA.com proxy; today's slate preferred; cross-check against odds coverage"})
    except Exception as exc:
        status.append({"feed":"NCAA D-I schedule","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    hoops_key = os.getenv("HOOPSAPI_API_KEY", "")
    games = []
    try:
        games = fetch_games(hoops_key)
        save_json(DATA / "raw" / "hoopsapi_games.json", games)
        odds_rows = normalize_odds(games)
        save_csv(DATA / "odds.csv", odds_rows)
        movement, _ = append_and_compare(odds_rows, DATA / "odds_history.csv", now.isoformat())
        save_csv(DATA / "market_movement.csv", movement)
        status.append({"feed":"HoopsAPI odds","status":"OK" if games else ("MISSING KEY" if not hoops_key else "EMPTY"),"rows":len(odds_rows),"detail":"10 free requests/day; full game and half main markets when offered"})
    except Exception as exc:
        status.append({"feed":"HoopsAPI odds","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    playbook_key = os.getenv("PLAYBOOK_API_KEY", "")
    if playbook_key:
        try:
            splits = fetch_splits(playbook_key)
            split_rows = unwrap_splits(splits)
            save_json(DATA / "raw" / "playbook_splits.json", splits)
            save_csv(DATA / "market_signals.csv", split_rows)
            status.append({"feed":"Playbook splits","status":"OK","rows":len(split_rows),"detail":"Aggregated tickets vs money share; not individual whale tickets"})
        except Exception as exc:
            status.append({"feed":"Playbook splits","status":"ERROR","rows":0,"detail":str(exc)[:220]})
        if os.getenv("PLAYBOOK_LARGE_WAGERS_ENABLED", "").lower() == "true":
            try:
                whale_rows = fetch_large_wagers(playbook_key, int(os.getenv("WHALE_MIN_USD", "1000")))
                save_json(DATA / "raw" / "playbook_large_wagers.json", whale_rows)
                save_csv(DATA / "large_wagers.csv", whale_rows)
                status.append({"feed":"Playbook large wagers","status":"OK","rows":len(whale_rows),"detail":"Exchange wager records; endpoint requires paid Starter plan"})
            except Exception as exc:
                status.append({"feed":"Playbook large wagers","status":"ERROR","rows":0,"detail":str(exc)[:220]})
        else:
            status.append({"feed":"Playbook large wagers","status":"DISABLED","rows":0,"detail":"Requires paid Starter plan and explicit enablement"})
    else:
        status += [
            {"feed":"Playbook splits","status":"MISSING KEY","rows":0,"detail":"Optional PLAYBOOK_API_KEY not configured"},
            {"feed":"Playbook large wagers","status":"MISSING KEY","rows":0,"detail":"No actual whale tickets can be verified without this provider feed"},
        ]

    divergence = [r for r in split_rows if isinstance(r.get("money_minus_ticket_pct"), (int,float)) and r["money_minus_ticket_pct"] >= 15]
    save_csv(REPORTS / "split_divergence_watch.csv", divergence)

    if lookup:
        for g in schedule_rows:
            p = project_game(g.get("home_team",""), g.get("away_team",""), lookup)
            if not p:
                continue
            p.update({"game_id":g.get("game_id"),"date":g.get("date"),"tip_time":g.get("tip_time")})
            projections.append(p)
            for ev in grade_market_rows(p, odds_rows):
                if str(ev.get("home_team","")).lower() == str(g.get("home_team","")).lower() and str(ev.get("away_team","")).lower() == str(g.get("away_team","")).lower():
                    evaluations.append(ev)

    save_csv(REPORTS / "projections.csv", projections)
    save_csv(REPORTS / "evaluations.csv", evaluations)
    save_csv(DATA / "availability.csv", [])
    settled = settle_all()
    performance = performance_summary()
    save_csv(REPORTS / "performance.csv", performance)
    status.append({"feed":"Tracker settlement","status":"OK","rows":len(settled),"detail":"Only settled picks with verified final scores; B-tier remains 0u unless marked placed_by_user"})
    render_report(REPORTS / "daily_report.md", games, odds_rows, projections, evaluations, split_rows, divergence, whale_rows, movement, status, performance)
    print(f"Settled picks this run: {len(settled)}")
    print(f"Generated report: {REPORTS / 'daily_report.md'}")

if __name__ == "__main__":
    main()

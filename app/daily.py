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
from models.projection import build_team_lookup, project_game, grade_market_rows
from reports.render import render_report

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
                normalized.append({
                    **base, "market": market, "side": side,
                    "ticket_pct": bets.get(side + "Percent"),
                    "money_pct": money.get(side + "Percent"),
                    "books_used": (values.get("source") or {}).get("booksUsed"),
                })
    return normalized

def game_key(home, away):
    norm = lambda s: " ".join(str(s or "").lower().replace("&","and").replace(".","").split())
    return norm(home) + "|" + norm(away)

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    season = now.year + (1 if now.month >= 7 else 0)
    status, projections, evaluations = [], [], []
    schedule_rows, odds_rows, split_rows, whale_rows = [], [], [], []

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
        status.append({"feed":"NCAA D-I schedule","status":"OK" if schedule_rows else "CHECK","rows":len(schedule_rows),"detail":"NCAA.com proxy; today's slate preferred; verify any unresolved date/name mappings"})
    except Exception as exc:
        status.append({"feed":"NCAA D-I schedule","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    hoops_key = os.getenv("HOOPSAPI_API_KEY", "")
    games = []
    try:
        games = fetch_games(hoops_key)
        save_json(DATA / "raw" / "hoopsapi_games.json", games)
        odds_rows = normalize_odds(games)
        save_csv(DATA / "odds.csv", odds_rows)
        status.append({"feed":"HoopsAPI odds","status":"OK" if games else ("MISSING KEY" if not hoops_key else "EMPTY"),"rows":len(odds_rows),"detail":"10 free requests/day; main and half markets when offered"})
    except Exception as exc:
        status.append({"feed":"HoopsAPI odds","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    playbook_key = os.getenv("PLAYBOOK_API_KEY", "")
    if playbook_key:
        try:
            splits = fetch_splits(playbook_key)
            split_rows = unwrap_splits(splits)
            save_json(DATA / "raw" / "playbook_splits.json", splits)
            save_csv(DATA / "market_signals.csv", split_rows)
            status.append({"feed":"Playbook splits","status":"OK","rows":len(split_rows),"detail":"Aggregate ticket/money percentages; not individual large wagers"})
        except Exception as exc:
            status.append({"feed":"Playbook splits","status":"ERROR","rows":0,"detail":str(exc)[:220]})
        large_key = os.getenv("PLAYBOOK_LARGE_WAGERS_ENABLED", "").lower() == "true"
        if large_key:
            try:
                whale_rows = fetch_large_wagers(playbook_key, int(os.getenv("WHALE_MIN_USD", "1000")))
                save_json(DATA / "raw" / "playbook_large_wagers.json", whale_rows)
                save_csv(DATA / "large_wagers.csv", whale_rows)
                status.append({"feed":"Playbook large wagers","status":"OK","rows":len(whale_rows),"detail":"Exchange wager records; pregame only"})
            except Exception as exc:
                status.append({"feed":"Playbook large wagers","status":"ERROR","rows":0,"detail":str(exc)[:220]})
        else:
            status.append({"feed":"Playbook large wagers","status":"DISABLED","rows":0,"detail":"Requires Starter plan and explicit enablement"})
    else:
        status.append({"feed":"Playbook splits","status":"MISSING KEY","rows":0,"detail":"Optional PLAYBOOK_API_KEY not configured"})
        status.append({"feed":"Playbook large wagers","status":"MISSING KEY","rows":0,"detail":"No actual whale tickets can be verified without the provider feed"})

    # Project every NCAA schedule game with ratings; market evaluations require matching odds.
    if lookup:
        for g in schedule_rows:
            p = project_game(g.get("home_team",""), g.get("away_team",""), lookup)
            if not p:
                continue
            p.update({"game_id":g.get("game_id"),"date":g.get("date"),"tip_time":g.get("tip_time")})
            projections.append(p)
            matched = [r for r in odds_rows if game_key(r.get("home_team"),r.get("away_team")) == game_key(g.get("home_team"),g.get("away_team"))]
            for ev in grade_market_rows(p, matched):
                evaluations.append(ev)

    save_csv(REPORTS / "projections.csv", projections)
    save_csv(REPORTS / "evaluations.csv", evaluations)
    save_csv(DATA / "availability.csv", [])
    render_report(REPORTS / "daily_report.md", games, odds_rows, projections, evaluations, split_rows, whale_rows, status)
    print(f"Generated report: {REPORTS / 'daily_report.md'}")

if __name__ == "__main__":
    main()

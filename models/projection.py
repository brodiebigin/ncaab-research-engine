"""Tempo/efficiency matchup projection with conservative uncertainty."""
import math
import pandas as pd

HOME_COURT_POINTS = 2.5
BASE_PACE_SD = 4.0

def _norm_team(name: str) -> str:
    return " ".join(str(name).lower().replace("&", "and").replace(".", "").split())

def build_team_lookup(ratings: pd.DataFrame) -> dict:
    lookup = {}
    for row in ratings.to_dict("records"):
        lookup[_norm_team(row.get("team", ""))] = row
    return lookup

def project_game(home: str, away: str, lookup: dict) -> dict | None:
    h, a = lookup.get(_norm_team(home)), lookup.get(_norm_team(away))
    if not h or not a:
        return None
    try:
        h_o, h_d, h_t = float(h["adjoe"]), float(h["adjde"]), float(h["adjt"])
        a_o, a_d, a_t = float(a["adjoe"]), float(a["adjde"]), float(a["adjt"])
    except (TypeError, ValueError, KeyError):
        return None
    pace = (h_t + a_t) / 2.0
    # Blend each team's adjusted offense with opponent adjusted defense.
    h_eff = (h_o + a_d) / 2.0
    a_eff = (a_o + h_d) / 2.0
    home_pts = pace * h_eff / 100.0 + HOME_COURT_POINTS
    away_pts = pace * a_eff / 100.0
    return {
        "home_team": home, "away_team": away, "projected_home": round(home_pts, 2),
        "projected_away": round(away_pts, 2), "projected_margin_home": round(home_pts-away_pts, 2),
        "projected_total": round(home_pts+away_pts, 2), "projected_pace": round(pace, 2),
        "home_rank": h.get("rank"), "away_rank": a.get("rank"),
        "model": "Torvik adjusted-efficiency matchup baseline",
        "uncertainty_note": "Baseline only; no player availability or matchup-specific adjustment",
    }

def normal_cdf(x: float, mean: float, sd: float) -> float:
    return 0.5 * (1.0 + math.erf((x-mean)/(sd*math.sqrt(2.0))))

def american_to_implied(odds: float) -> float:
    odds = float(odds)
    return (-odds)/((-odds)+100) if odds < 0 else 100/(odds+100)

def ev_per_unit(prob: float, american_odds: float) -> float:
    odds = float(american_odds)
    profit = 100/abs(odds) if odds < 0 else odds/100
    return prob * profit - (1-prob)

def grade_market_rows(projection: dict, odds_rows: list[dict]) -> list[dict]:
    out = []
    for row in odds_rows:
        if row.get("period") != "ft":
            continue
        market, side = row.get("market"), row.get("side")
        try:
            price = float(row["odds"])
        except (TypeError, ValueError, KeyError):
            continue
        if market == "spread":
            # HoopsAPI handicap is the home team's line. Convert to home margin threshold.
            line = float(row["line"])
            mean = projection["projected_margin_home"]
            sd = 11.5
            threshold = -line if side == "home" else line
            prob = normal_cdf(threshold, mean, sd) if side == "away" else 1-normal_cdf(threshold, mean, sd)
            market_label = f"{side} spread {line:+g}"
        elif market == "total":
            line = float(row["line"])
            mean = projection["projected_total"]
            sd = 14.5
            prob = 1-normal_cdf(line, mean, sd) if side == "over" else normal_cdf(line, mean, sd)
            market_label = f"{side} {line:g}"
        elif market == "moneyline":
            mean = projection["projected_margin_home"]
            # Logistic approximation calibrated to ~11.5 point game-margin SD.
            home_prob = 1/(1+math.exp(-mean/8.8))
            prob = home_prob if side == "home" else 1-home_prob
            market_label = f"{side} moneyline"
        else:
            continue
        implied = american_to_implied(price)
        ev = ev_per_unit(prob, price)
        out.append({
            **row, "selection": market_label, "model_probability": round(prob,4),
            "break_even_probability": round(implied,4), "edge_probability": round(prob-implied,4),
            "expected_value_per_unit": round(ev,4),
            "classification": "candidate" if ev >= 0.03 else "pass",
        })
    return out

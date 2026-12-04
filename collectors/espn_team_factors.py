"""Derive NCAA men's basketball Four Factors from ESPN game box scores."""
import re

from collectors.http import get_json

BASE = (
    "https://site.api.espn.com/apis/site/v2/sports/"
    "basketball/mens-college-basketball/summary"
)


def _normalized(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _stat_map(team_block):
    stats = {}
    for item in team_block.get("statistics") or []:
        name = _normalized(item.get("name") or item.get("label"))
        value = item.get("displayValue", item.get("value"))
        if name:
            stats[name] = value
    return stats


def _number(stats, aliases):
    for alias in aliases:
        value = stats.get(_normalized(alias))
        if value is None:
            continue
        try:
            return float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            continue
    return None


def _made_attempted(stats, aliases):
    for alias in aliases:
        value = stats.get(_normalized(alias))
        if value is None:
            continue
        match = re.search(r"(\d+)\s*[-/]\s*(\d+)", str(value))
        if match:
            return float(match.group(1)), float(match.group(2))
    return None


def _team_box(team_block):
    stats = _stat_map(team_block)
    fg = _made_attempted(stats, ("fieldGoalsMade-fieldGoalsAttempted", "fieldGoals", "fg"))
    three = _made_attempted(stats, (
        "threePointFieldGoalsMade-threePointFieldGoalsAttempted",
        "threePointFieldGoals", "threePointers", "3pt",
    ))
    free = _made_attempted(stats, ("freeThrowsMade-freeThrowsAttempted", "freeThrows", "ft"))
    oreb = _number(stats, ("offensiveRebounds", "offensiveRebound", "oreb"))
    dreb = _number(stats, ("defensiveRebounds", "defensiveRebound", "dreb"))
    turnovers = _number(stats, ("totalTurnovers", "turnovers", "turnover", "to"))
    if not all((fg, three, free)) or None in (oreb, dreb, turnovers):
        name = (team_block.get("team") or {}).get("displayName", "unknown team")
        raise ValueError(f"Incomplete ESPN team box score for {name}")
    fgm, fga = fg
    tpm, _ = three
    ftm, fta = free
    if fga <= 0 or fta < 0 or oreb < 0 or dreb < 0 or turnovers < 0:
        raise ValueError("ESPN box score contains impossible team totals")
    return {
        "fgm": fgm, "fga": fga, "tpm": tpm, "ftm": ftm, "fta": fta,
        "oreb": oreb, "dreb": dreb, "turnovers": turnovers,
    }


def _rates(own, opponent):
    possessions = own["fga"] + 0.475 * own["fta"] + own["turnovers"]
    rebound_chances = own["oreb"] + opponent["dreb"]
    defensive_rebound_chances = own["dreb"] + opponent["oreb"]
    if possessions <= 0 or rebound_chances <= 0 or defensive_rebound_chances <= 0:
        raise ValueError("ESPN box score has invalid Four Factors denominators")
    return {
        "efg_pct": 100.0 * (own["fgm"] + 0.5 * own["tpm"]) / own["fga"],
        "to_pct": 100.0 * own["turnovers"] / possessions,
        "or_pct": 100.0 * own["oreb"] / rebound_chances,
        "dr_pct": 100.0 * own["dreb"] / defensive_rebound_chances,
        "ftr": own["fta"] / own["fga"],
    }


def parse_event_four_factors(payload):
    """Return one row per team with opponent-derived defensive Four Factors."""
    teams = (payload.get("boxscore") or {}).get("teams") or []
    if len(teams) != 2:
        raise ValueError("ESPN event must contain exactly two team box scores")
    parsed = []
    for block in teams:
        team = (block.get("team") or {}).get("displayName")
        if not team:
            raise ValueError("ESPN team box score is missing its display name")
        parsed.append((team, _team_box(block)))
    event_id = (payload.get("header") or {}).get("id")
    rows = []
    for index, (team, own) in enumerate(parsed):
        opponent, opp = parsed[1 - index]
        offense, defense = _rates(own, opp), _rates(opp, own)
        rows.append({
            "team": team, "opponent": opponent,
            "efg_pct": offense["efg_pct"], "efg_pct_def": defense["efg_pct"],
            "to_pct": offense["to_pct"], "to_pct_def": defense["to_pct"],
            "or_pct": offense["or_pct"], "dr_pct": offense["dr_pct"],
            "ftr": offense["ftr"], "ftr_def": defense["ftr"],
            "event_id": event_id, "source": "ESPN public game summary box score",
        })
    return rows


def fetch_event_four_factors(event_id):
    """Fetch one ESPN event and reject it unless ESPN marks it completed."""
    payload = get_json(BASE, params={"event": str(event_id)})
    competitions = (payload.get("header") or {}).get("competitions") or []
    status = ((competitions[0].get("status") or {}).get("type") or {}) if competitions else {}
    if status.get("completed") is not True:
        raise ValueError(f"ESPN event {event_id} is not verified completed")
    return parse_event_four_factors(payload)

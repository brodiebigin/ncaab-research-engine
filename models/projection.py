"""Tempo/efficiency matchup projection with conservative uncertainty."""
import math
import re
import unicodedata
import pandas as pd

HOME_COURT_POINTS = 2.5
TEAM_ALIASES = {
    "western ill": "western illinois",
    "w illinois": "western illinois",
    "w illinois": "western illinois",
    "coppin st": "coppin st",
    "central conn st": "central connecticut",
    "southeast mo st": "southeast missouri st",
    "northern ariz": "northern arizona",
    "niu": "northern illinois",
    "csu bakersfield": "cal st bakersfield",
    "cal state bakersfield": "cal st bakersfield",
    "cal st fullerton": "cal st fullerton",
    "csun": "cal st northridge",
    # NCAA scoreboard / Torvik naming differences observed in real slates.
    "washington state": "washington st",
    "washington st": "washington st",
    "southern ill": "southern illinois",
    "southern illinois": "southern illinois",
    "northern colo": "northern colorado",
    "northern colorado": "northern colorado",
    "utrgv": "ut rio grande valley",
    "texas rio grande valley": "ut rio grande valley",
    "ut rio grande valley": "ut rio grande valley",
    "nicholls": "nicholls st",
    "nicholls state": "nicholls st",
    "nicholls st": "nicholls st",
    "portland st": "portland st",
    "portland state": "portland st",
    "eastern wash": "eastern washington",
    "eastern washington": "eastern washington",
    "uc san diego": "uc san diego",
    "california baptist": "cal baptist",
    "cal baptist": "cal baptist",
    "st francis il": "st francis il",
    "saint francis il": "st francis il",
    "central conn st": "central connecticut",
    "central connecticut st": "central connecticut",
    "southeast mo st": "southeast missouri st",
    "southeast missouri state": "southeast missouri st",
    "wright st": "wright st",
    "wright state": "wright st",
    "weber st": "weber st",
    "weber state": "weber st",
    "idaho st": "idaho st",
    "idaho state": "idaho st",
    "north dakota st": "north dakota st",
    "north dakota state": "north dakota st",
    "cal st fullerton": "cal st fullerton",
    "cal state fullerton": "cal st fullerton",
    "long beach st": "long beach st",
    "long beach state": "long beach st",
    "sacramento st": "sacramento st",
    "sacramento state": "sacramento st",
    "st thomas mn": "st thomas",
    "university of st thomas": "st thomas",
    "grambling": "grambling st",
    "grambling state": "grambling st",
    "grambling st": "grambling st",
    # State-name variants observed in NCAA schedule vs HoopsAPI market feeds.
    "tennessee state": "tennessee st",
    "tennessee st": "tennessee st",
    "kansas state": "kansas st",
    "kansas st": "kansas st",
    "norfolk state": "norfolk st",
    "norfolk st": "norfolk st",
    # HoopsAPI abbreviations and regional school-name variants.
    "coppin state": "coppin st",
    "wisc green bay": "green bay",
    "wisc milwaukee": "milwaukee",
    "arkansas state": "arkansas st",
    "missouri state": "missouri st",
    "cal irvine": "uc irvine",
    "cal riverside": "uc riverside",
    "cal state northridge": "cal st northridge",
    "cal poly slo": "cal poly",
    "st johns ny": "st johns",
    "cs fullerton": "cal st fullerton",
    # ESPN scoreboard abbreviations / short display names.
    "c connecticut": "central connecticut",
    "se missouri": "southeast missouri st",
    "n illinois": "northern illinois",
    "n arizona": "northern arizona",
    "n colorado": "northern colorado",
    "n dakota st": "north dakota st",
    "bakersfield": "cal st bakersfield",
    "santa barbara": "uc santa barbara",
    "csu northridge": "cal st northridge",
    "fullerton": "cal st fullerton",
    "e washington": "eastern washington",
    "e oregon": "eastern oregon",
    "ca baptist": "cal baptist",
    "ut rio grande": "ut rio grande valley",
    "n central mn": "north central mn",
    "s illinois": "southern illinois",
    "va lynchburg": "virginia lynchburg",
    "mission": "mission u",
    "uconn": "connecticut",
    "connecticut": "connecticut",
    "w illinois": "western illinois",
    "western ill": "western illinois",
    "w ill": "western illinois",
    "va lynchburg": "virginia lynchburg",
    "virginia lynchburg": "virginia lynchburg",
    # Additional ESPN short names reconciled against the Dec. 2 NCAA scoreboard.
    "c arkansas": "central arkansas",
    "central ark": "central arkansas",
    "ohio st": "ohio state",
    "miami": "miami fl",
    "miami hurricanes": "miami fl",
    "miami redhawks": "miami ohio",
    "miami oh": "miami ohio",
    "usc": "southern california",
    "army": "army west point",
    "w carolina": "western carolina",
    "western caro": "western carolina",
    "md eastern": "maryland eastern shore",
    "umes": "maryland eastern shore",
    "e michigan": "eastern michigan",
    "eastern mich": "eastern michigan",
    "umass": "massachusetts",
    "psu york": "penn state york",
    "penn st york": "penn state york",
    "psu scranton": "penn state scranton",
    "penn st scranton": "penn state scranton",
    "e kentucky": "eastern kentucky",
    "eastern ky": "eastern kentucky",
    "sc state": "south carolina state",
    "fiu": "florida international",
    "fau": "florida atlantic",
    "trinity co jax": "trinity baptist",
    "coastal": "coastal carolina",
    "loyola md": "loyola maryland",
    "sc upstate": "usc upstate",
    "ga southern": "georgia southern",
    "uncw": "unc wilmington",
    "unc wilmington": "unc wilmington",
    "long island": "liu",
    "purdue fw": "purdue fort wayne",
    "n kentucky": "northern kentucky",
    "northern ky": "northern kentucky",
    "w michigan": "western michigan",
    "western mich": "western michigan",
    "ul monroe": "louisiana monroe",
    "louisiana monroe": "louisiana monroe",
    "ulm": "louisiana monroe",
    "ulm": "louisiana monroe",
    "sc st": "south carolina state",
    "uic": "illinois chicago",
    "queens university": "queens nc",
    "south carolina upstate": "usc upstate",
    "long island university": "liu",
    "american university": "american",
    "ole miss": "mississippi",
    "app st": "appalachian st",
    "pennsylvania": "penn",
    "ualbany": "albany",
    "se louisiana": "southeastern louisiana",
    "omaha": "nebraska omaha",
    "seattle u": "seattle",
    "texas aandm corpus christi": "texas aandm corpus chris",
    "mcneese": "mcneese st",
    "kansas city": "umkc",
    "ut martin": "tennessee martin",
    "c michigan": "central michigan",
    "central mich": "central michigan",
    "ball st": "ball state",
    "e illinois": "eastern illinois",
    "illinois st": "illinois state",
    "hou christian": "houston christian",
    "ar pine bluff": "arkansas pine bluff",
    "eastern ore": "eastern oregon",
    "south fla": "south florida",
    "col of charleston": "college of charleston",
    "charleston": "college of charleston",
    "lamar": "lamar university",
    "south carolina st": "south carolina state",
    "fla atlantic": "florida atlantic",
    "queens": "queens nc",
    "kent st": "kent state",
    "eastern ill": "eastern illinois",
    "ark pine bluff": "arkansas pine bluff",
    # Additional Dec. 4 slate aliases confirmed against the current Torvik ratings export.
    "fdu": "fairleigh dickinson",
    "fairleigh dickinson": "fairleigh dickinson",
    "sam houston": "sam houston st",
    "sam houston state": "sam houston st",
    "sam houston st": "sam houston st",
    "lmu": "loyola marymount",
    "lmu ca": "loyola marymount",
    "loyola marymount": "loyola marymount",
    "uni": "northern iowa",
    "northern iowa": "northern iowa",
    "prairie view": "prairie view a&m",
    "prairie view am": "prairie view a&m",
    "prairie view aandm": "prairie view a&m",
    "jarvis chrstn": "jarvis christian",
    "jarvis christian": "jarvis christian",
    # Additional HoopsAPI / NCAA scoreboard variants found in Dec. 3-7 archive reconciliation.
    "detroit": "detroit mercy",
    "east tenn state": "east tenn st",
    "etsu": "east tenn st",
    "iu indy": "iu indianapolis",
    "ipfw": "purdue fort wayne",
    "md eastern shore": "maryland eastern shore",
    "nc aandt": "north carolina aandt",
    "nc central": "north carolina central",
    "nc greensboro": "unc greensboro",
    "umbc": "maryland baltimore county",
    "md baltimore county": "maryland baltimore county",
    "western ky": "western kentucky",
    "charleston so": "charleston southern",
    "sfa": "stephen f austin",
    "lsu new orleans": "new orleans",
    "nc wilmington": "unc wilmington",
    "fgcu": "florida gulf coast",
    "st josephs": "saint josephs",
    "albany ny": "albany",
    "middle tenn": "middle tennessee st",
    "middle tennessee": "middle tennessee st",
    "mtsu": "middle tennessee st",
    "texas aandm corpus": "texas aandm corpus chris",
    "texas aandm cc": "texas aandm corpus chris",
    "siue": "siu edwardsville",
    "texas san antonio": "utsa",
    "miami florida": "miami fl",
    "central florida": "ucf",
    "st peters": "saint peters",
    "ul lafayette": "louisiana",
    "charlotte u": "charlotte",
    "se missouri st": "southeast missouri st",
    "arkansas little rock": "little rock",
    "mississippi val": "mississippi valley st",
    "uiw": "incarnate word",
    "southeastern la": "southeastern louisiana",

    # Final schedule abbreviations found in the Dec. 6-7 event reconciliation.
    "southern ind": "southern indiana",
    "north ala": "north alabama",
    "aandm corpus christi": "texas aandm corpus chris",

}

def _norm_team(name: str) -> str:
    raw = unicodedata.normalize("NFKD", str(name).lower())
    raw = raw.encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-z0-9 ]", "", raw.replace("&", "and").replace("-", " "))
    value = " ".join(value.split())
    value = re.sub(r"\bstate\b", "st", value)
    return TEAM_ALIASES.get(value, value)

def build_team_lookup(ratings: pd.DataFrame) -> dict:
    lookup = {}
    source_names = {}
    for row in ratings.to_dict("records"):
        key = _norm_team(row.get("team", ""))
        if not key:
            continue
        if key in lookup:
            previous = source_names[key]
            current = str(row.get("team", ""))
            raise ValueError(f"Team alias collision: {previous!r} and {current!r} both normalize to {key!r}")
        lookup[key] = row
        source_names[key] = str(row.get("team", ""))
    return lookup

def project_game(home: str, away: str, lookup: dict, neutral_site: bool = False) -> dict | None:
    h, a = lookup.get(_norm_team(home)), lookup.get(_norm_team(away))
    if not h or not a:
        return None
    try:
        h_o, h_d, h_t = float(h["adjoe"]), float(h["adjde"]), float(h["adjt"])
        a_o, a_d, a_t = float(a["adjoe"]), float(a["adjde"]), float(a["adjt"])
    except (TypeError, ValueError, KeyError):
        return None
    pace = (h_t + a_t) / 2.0
    h_eff, a_eff = (h_o + a_d) / 2.0, (a_o + h_d) / 2.0
    hca = 0.0 if neutral_site else HOME_COURT_POINTS
    # Preserve the original baseline home-court adjustment: add the full HCA to the home score.
    # The experimental v2 model separately tests a margin-only HCA treatment.
    home_pts = pace * h_eff / 100.0 + hca
    away_pts = pace * a_eff / 100.0
    return {
        "home_team": home, "away_team": away, "projected_home": round(home_pts, 2),
        "projected_away": round(away_pts, 2), "projected_margin_home": round(home_pts-away_pts, 2),
        "projected_total": round(home_pts+away_pts, 2), "projected_pace": round(pace, 2),
        "home_rank": h.get("rank"), "away_rank": a.get("rank"),
        "model": "Torvik adjusted-efficiency matchup baseline", "neutral_site": bool(neutral_site),
        "uncertainty_note": "Uncalibrated baseline; no availability or matchup-specific adjustment",
    }



def project_game_v3(home: str, away: str, lookup: dict, neutral_site: bool = False) -> dict | None:
    """Experimental V3: V1 efficiency matchup with margin-only home-court treatment.

    Unlike V1, venue advantage is split equally between the two team scores.
    This preserves the V1 projected margin while removing the artificial 2.5-point
    venue contribution from the projected game total. V3 is diagnostic only.
    """
    baseline = project_game(home, away, lookup, neutral_site=neutral_site)
    if baseline is None:
        return None
    hca = 0.0 if neutral_site else HOME_COURT_POINTS
    home_pts = float(baseline["projected_home"]) - hca / 2.0
    away_pts = float(baseline["projected_away"]) - hca / 2.0
    return {
        "v3_projected_home": round(home_pts, 2),
        "v3_projected_away": round(away_pts, 2),
        "v3_projected_margin_home": round(home_pts - away_pts, 2),
        "v3_projected_total": round(home_pts + away_pts, 2),
        "v3_model": "experimental_v3_hca_neutral_total",
        "v3_hca_treatment": "margin_only_split_home_advantage",
    }


def _factor_value(row: dict, key: str):
    try:
        value = float(row[key])
        return value if math.isfinite(value) else None
    except (KeyError, TypeError, ValueError):
        return None


def filter_factor_rows_to_rated_teams(rows, rated_team_lookup: dict) -> list[dict]:
    """Keep only factor rows whose normalized team is present in the D-I ratings lookup."""
    eligible = set(rated_team_lookup)
    filtered = []
    for row in rows:
        key = _norm_team(row.get("team", ""))
        if key in eligible:
            filtered.append(dict(row))
    return filtered


def build_factor_lookup(rows) -> dict:
    """Build a collision-safe team Four Factors lookup using shared team aliases."""
    lookup = {}
    for row in rows:
        name = str(row.get("team", "")).strip()
        key = _norm_team(name)
        if not key:
            continue
        if key in lookup:
            raise ValueError(
                f"Four Factors team alias collision: {lookup[key].get('team')!r} "
                f"and {name!r} both normalize to {key!r}"
            )
        lookup[key] = row
    return lookup


def _four_factor_efficiency_adjustment(offense: dict, opponent: dict):
    """Conservative matchup adjustment in points per 100 possessions.

    Rates use the Torvik export's native units: eFG/TO/OR are percentage points;
    FTR is a ratio. These are transparent research priors, not fitted coefficients.
    The total adjustment is tightly capped until walk-forward evidence supports
    learning or widening the weights.
    """
    own_efg = _factor_value(offense, "efg_pct")
    opp_efg_allowed = _factor_value(opponent, "efg_pct_def")
    own_to = _factor_value(offense, "to_pct")
    opp_to_forced = _factor_value(opponent, "to_pct_def")
    own_or = _factor_value(offense, "or_pct")
    opp_dr = _factor_value(opponent, "dr_pct")
    own_ftr = _factor_value(offense, "ftr")
    opp_ftr_allowed = _factor_value(opponent, "ftr_def")
    values = (own_efg, opp_efg_allowed, own_to, opp_to_forced,
              own_or, opp_dr, own_ftr, opp_ftr_allowed)
    if any(value is None for value in values):
        return None
    # Reject unit mismatches and impossible rates rather than applying a
    # plausible-looking adjustment to malformed source data.
    if not (30.0 <= own_efg <= 70.0 and 30.0 <= opp_efg_allowed <= 70.0):
        return None
    if not (5.0 <= own_to <= 35.0 and 5.0 <= opp_to_forced <= 35.0):
        return None
    if not (10.0 <= own_or <= 50.0 and 50.0 <= opp_dr <= 90.0):
        return None
    if not (0.10 <= own_ftr <= 0.60 and 0.10 <= opp_ftr_allowed <= 0.60):
        return None

    expected_efg = (own_efg + opp_efg_allowed) / 2.0
    expected_to = (own_to + opp_to_forced) / 2.0
    expected_or = (own_or + (100.0 - opp_dr)) / 2.0
    expected_ftr = (own_ftr + opp_ftr_allowed) / 2.0

    adjustment = (
        1.10 * (expected_efg - 50.0)
        + 0.90 * (18.0 - expected_to)
        + 0.35 * (expected_or - 30.0)
        + 35.0 * (expected_ftr - 0.30)
    )
    # The sample-size shrinkage is part of this feature's safety contract.
    # Never apply an unshrunk factor adjustment when either team's game count
    # is absent, invalid, or non-positive.
    own_games = _factor_value(offense, "games_played")
    opponent_games = _factor_value(opponent, "games_played")
    if own_games is None or opponent_games is None:
        return None
    if own_games <= 0 or opponent_games <= 0:
        return None
    paired_games = min(own_games, opponent_games)
    adjustment *= paired_games / (paired_games + 3.0)
    return max(-4.0, min(4.0, adjustment))


def project_game_v2(
    home: str, away: str, lookup: dict, neutral_site: bool = False,
    factor_lookup: dict | None = None,
) -> dict | None:
    """Experimental efficiency/interaction model with optional Four Factors.

    V1 is unchanged. V2 uses conservative, capped Four Factors matchup priors
    only when both teams have complete validated feature rows. Missing factors
    are explicitly reported and never silently treated as neutral evidence.
    """
    h, a = lookup.get(_norm_team(home)), lookup.get(_norm_team(away))
    if not h or not a:
        return None
    try:
        h_o, h_d, h_t = float(h["adjoe"]), float(h["adjde"]), float(h["adjt"])
        a_o, a_d, a_t = float(a["adjoe"]), float(a["adjde"]), float(a["adjt"])
    except (TypeError, ValueError, KeyError):
        return None
    pace = (h_t + a_t) / 2.0
    h_eff = (h_o + a_d) / 2.0 + 0.15 * ((h_o - 100.0) * (a_d - 100.0) / 100.0)
    a_eff = (a_o + h_d) / 2.0 + 0.15 * ((a_o - 100.0) * (h_d - 100.0) / 100.0)

    factor_status = "UNAVAILABLE"
    factor_source = "NONE"
    h_factor_adj = a_factor_adj = 0.0
    h_factor_games = a_factor_games = None
    if factor_lookup:
        hf = factor_lookup.get(_norm_team(home))
        af = factor_lookup.get(_norm_team(away))
        if hf is not None and af is not None:
            h_adj = _four_factor_efficiency_adjustment(hf, af)
            a_adj = _four_factor_efficiency_adjustment(af, hf)
            if h_adj is not None and a_adj is not None:
                h_factor_adj, a_factor_adj = h_adj, a_adj
                h_factor_games = _factor_value(hf, "games_played")
                a_factor_games = _factor_value(af, "games_played")
                factor_status = "APPLIED"
                home_source = str(hf.get("source", "BART_TORVIK")).upper()
                away_source = str(af.get("source", "BART_TORVIK")).upper()
                if "ESPN" in home_source and "ESPN" in away_source:
                    factor_source = "ESPN"
                elif "TORVIK" in home_source and "TORVIK" in away_source:
                    factor_source = "TORVIK"
                else:
                    factor_source = "MIXED"
            else:
                factor_status = "INCOMPLETE_TEAM_FACTORS"
        else:
            factor_status = "MISSING_TEAM_FACTORS"

    h_eff += h_factor_adj
    a_eff += a_factor_adj
    hca = 0.0 if neutral_site else HOME_COURT_POINTS
    home_pts = pace * h_eff / 100.0 + hca / 2.0
    away_pts = pace * a_eff / 100.0 - hca / 2.0
    return {
        "v2_projected_home": round(home_pts, 2),
        "v2_projected_away": round(away_pts, 2),
        "v2_projected_margin_home": round(home_pts-away_pts, 2),
        "v2_projected_total": round(home_pts+away_pts, 2),
        "v2_projected_pace": round(pace, 2),
        "v2_home_four_factor_adjustment_per100": round(h_factor_adj, 4),
        "v2_away_four_factor_adjustment_per100": round(a_factor_adj, 4),
        "v2_four_factor_status": factor_status,
        "v2_four_factor_source": factor_source,
        "v2_home_factor_games": h_factor_games,
        "v2_away_factor_games": a_factor_games,
        "v2_model": (
            f"v2_four_factor_matchup_prior_v2_{factor_source.lower()}"
            if factor_status == "APPLIED" else "v2_interaction_fallback_v2"
        ),
    }

def normal_cdf(x: float, mean: float, sd: float) -> float:
    return 0.5 * (1.0 + math.erf((x-mean)/(sd*math.sqrt(2.0))))

def _validated_probability(prob: float) -> float:
    value = float(prob)
    if not math.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("Probability must be finite and between 0 and 1")
    return value


def _validated_american_odds(odds: float) -> float:
    value = float(odds)
    if not math.isfinite(value) or value == 0 or abs(value) < 100:
        raise ValueError("American odds must be finite, nonzero, and at least 100 in absolute value")
    return value


def _validated_decimal_odds(odds: float) -> float:
    value = float(odds)
    if not math.isfinite(value) or value <= 1.0:
        raise ValueError("Decimal odds must be finite and greater than 1.0")
    return value


def american_to_implied(odds: float) -> float:
    odds = _validated_american_odds(odds)
    return (-odds)/((-odds)+100) if odds < 0 else 100/(odds+100)


def ev_per_unit(prob: float, american_odds: float) -> float:
    prob = _validated_probability(prob)
    odds = _validated_american_odds(american_odds)
    profit = 100/abs(odds) if odds < 0 else odds/100
    return prob * profit - (1-prob)


def decimal_to_implied(decimal_odds: float) -> float:
    odds = _validated_decimal_odds(decimal_odds)
    return 1.0 / odds


def ev_per_unit_decimal(prob: float, decimal_odds: float) -> float:
    prob = _validated_probability(prob)
    odds = _validated_decimal_odds(decimal_odds)
    return prob * (odds - 1.0) - (1.0 - prob)


def grade_market_rows(projection: dict, odds_rows: list[dict]) -> list[dict]:
    """Evaluate supported markets defensively; malformed prices never abort a slate."""
    out = []
    for row in odds_rows:
        period = str(row.get("period", "")).lower()
        if period not in ("ft", "h1"):
            continue
        half = period == "h1"
        market, side = row.get("market"), row.get("side")
        model_market_gap = None
        gap_review_threshold = None
        try:
            price = float(row["odds"])
            if not math.isfinite(price):
                continue
            output_row = dict(row)
            model_market_gap = None
            gap_review_threshold = 0.0
            if market == "spread":
                if side not in ("home", "away"):
                    continue
                line = float(row["line"])
                source_convention = str(row.get("line_convention", "home_handicap")).lower()
                if source_convention == "selected_side":
                    selected_line = line
                    home_handicap_line = line if side == "home" else -line
                else:
                    home_handicap_line = line
                    selected_line = line if side == "home" else -line
                mean = float(projection["projected_margin_home"]) * (0.49 if half else 1.0)
                sd = 8.2 if half else 11.5
                home_cover = 1-normal_cdf(-home_handicap_line, mean, sd)
                prob = home_cover if side == "home" else 1-home_cover
                market_label = f"{side} spread {selected_line:+g}"
                model_market_gap = abs(mean - (-home_handicap_line))
                gap_review_threshold = 12.0
                output_row.update({
                    "line": selected_line,
                    "selection_line": selected_line,
                    "line_convention": "selected_side",
                    "home_handicap_line": home_handicap_line,
                })
            elif market == "total":
                if side not in ("over", "under"):
                    continue
                line = float(row["line"])
                mean = float(projection["projected_total"]) * (0.49 if half else 1.0)
                sd = 10.5 if half else 14.5
                prob = 1-normal_cdf(line, mean, sd) if side == "over" else normal_cdf(line, mean, sd)
                market_label = f"{side} {line:g}"
                model_market_gap = abs(mean - line)
                gap_review_threshold = 15.0
            elif market in ("team_total_home", "team_total_away"):
                if side not in ("over", "under"):
                    continue
                team_key = "projected_home" if market == "team_total_home" else "projected_away"
                line = float(row["line"])
                mean = float(projection[team_key]) * (0.49 if half else 1.0)
                sd = 7.0 if half else 9.8
                prob = 1-normal_cdf(line, mean, sd) if side == "over" else normal_cdf(line, mean, sd)
                market_label = f"{'home' if market == 'team_total_home' else 'away'} team {side} {line:g}"
                model_market_gap = abs(mean - line)
                gap_review_threshold = 12.0
            elif market == "moneyline" and not half:
                if side not in ("home", "away"):
                    continue
                mean = float(projection["projected_margin_home"])
                home_prob = 1/(1+math.exp(-mean/8.8))
                prob = home_prob if side == "home" else 1-home_prob
                market_label = f"{side} moneyline"
            else:
                continue
            if not math.isfinite(prob):
                continue
            prob = min(1.0, max(0.0, prob))
            odds_format = str(row.get("odds_format", "american") or "american").lower()
            if odds_format == "decimal":
                implied, ev = decimal_to_implied(price), ev_per_unit_decimal(prob, price)
            elif odds_format == "american":
                if price == 0:
                    continue
                implied, ev = american_to_implied(price), ev_per_unit(prob, price)
            else:
                continue
            if not math.isfinite(implied) or not math.isfinite(ev):
                continue
        except (TypeError, ValueError, KeyError, OverflowError, ZeroDivisionError):
            continue
        minimum_decimal = (1.03 / prob) if prob > 0 else None
        if minimum_decimal is None:
            minimum_american = None
        elif minimum_decimal >= 2.0:
            minimum_american = (minimum_decimal - 1.0) * 100.0
        else:
            minimum_american = -100.0 / (minimum_decimal - 1.0)
        probability_gap = abs(prob - implied)
        gap_review = ((model_market_gap is not None and model_market_gap >= gap_review_threshold)
                      or probability_gap >= 0.10)
        classification = ("REVIEW_MODEL_MARKET_GAP" if gap_review else
                          "research candidate" if ev >= 0.03 else "pass")
        out.append({
            **output_row, "selection": market_label, "model_probability": round(prob, 6),
            "odds_format": odds_format, "break_even_probability": round(implied, 6),
            "edge_probability": round(prob-implied, 6),
            "expected_value_per_unit": round(ev, 6),
            "minimum_decimal_odds_3pct_ev": round(minimum_decimal, 4) if minimum_decimal is not None else None,
            "minimum_american_odds_3pct_ev": round(minimum_american, 1) if minimum_american is not None else None,
            "model_market_gap_points": round(model_market_gap, 2) if model_market_gap is not None else None,
            "model_market_gap_probability": round(probability_gap, 6),
            "market_gap_review": gap_review,
            "classification": classification,
            # Fixed probability scales remain uncalibrated assumptions.
            "probability_calibration_status": "UNCALIBRATED",
            "edge_is_verified": False,
            "eligible_for_official_card": False,
        })
    return out

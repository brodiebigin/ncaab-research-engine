"""Winner-first candidate discovery without price-based suppression.

This is a ranking/reporting layer, not a betting authorization model. It keeps
high-probability outcomes and parlay-leg research separate from straight-bet EV.
Every probability from the current projection engine is explicitly uncalibrated.
"""
import math
from datetime import datetime


def _number(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _stable_key(row):
    return "|".join(str(row.get(key)) if row.get(key) is not None else "" for key in (
        "game_id", "model_version", "market", "period", "side", "line",
        "book", "odds", "odds_format", "captured_at",
    ))




def _decimal_price(odds, odds_format):
    try:
        price = float(odds)
        if odds_format == 'decimal':
            return price if price > 1 else None
        if odds_format == 'american':
            if price > 0:
                return 1.0 + price / 100.0
            if price < 0:
                return 1.0 + 100.0 / abs(price)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return None


def _outcome_key(row):
    return '|'.join(str(row.get(key)) if row.get(key) is not None else '' for key in ('game_id', 'model_version', 'market', 'period', 'side', 'line'))


def _quote_timestamp(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def _best_quote_per_outcome(rows):
    """Choose best payout but disclose whether that quote is older than available peers."""
    grouped = {}
    for row in rows:
        grouped.setdefault(_outcome_key(row), []).append(row)
    selected = []
    for quotes in grouped.values():
        best = None
        best_price = None
        for row in quotes:
            price = _decimal_price(row.get("odds"), row.get("odds_format"))
            if best is None or (price is not None and (best_price is None or price > best_price)):
                best, best_price = row, price
        timestamps = [(row, _quote_timestamp(row.get("quote_timestamp"))) for row in quotes]
        valid_times = [stamp for _, stamp in timestamps if stamp is not None]
        latest = max(valid_times) if valid_times else None
        chosen_time = _quote_timestamp(best.get("quote_timestamp"))
        best["latest_available_quote_timestamp"] = (
            latest.isoformat() if latest is not None else ""
        )
        if chosen_time is None:
            best["quote_freshness"] = "TIMESTAMP_MISSING_OR_INVALID"
        elif latest is not None and chosen_time < latest:
            best["quote_freshness"] = "OLDER_THAN_LATEST_AVAILABLE"
        else:
            best["quote_freshness"] = "LATEST_TIMESTAMP_AVAILABLE"
        best["quote_freshness_scope"] = "relative_to_quotes_in_this_candidate_pool_not_current_market_validation"
        selected.append(best)
    return selected


def build_candidate_pool(evaluations):
    """Return independent ranked lists; no EV, odds, or price threshold deletes candidates."""
    groups = {
        "likely_winners": [], "parlay_legs": [], "straight_bets": [],
        "betting_candidates": [], "extreme_price_moneylines": [],
        "underdogs": [], "totals": [], "first_half": [], "all_markets": [],
    }
    seen = set()
    for source in evaluations or []:
        row = dict(source)
        key = _stable_key(row)
        if key in seen:
            continue
        seen.add(key)
        probability = _number(row.get("model_probability"))
        ev = _number(row.get("expected_value_per_unit"))
        market = str(row.get("market") or "").lower()
        period = str(row.get("period") or "").lower()
        decimal_price = _decimal_price(row.get("odds"), row.get("odds_format", "american"))
        extreme_price_moneyline = market == "moneyline" and decimal_price is not None and decimal_price < 1.10
        candidate = {
            "game_id": row.get("game_id"), "date": row.get("date"),
            "matchup": f"{row.get('away_team', '')} at {row.get('home_team', '')}",
            "home_team": row.get("home_team"), "away_team": row.get("away_team"),
            "model_version": row.get("model_version"), "market": market,
            "period": period, "side": row.get("side"),
            "line": row.get("selection_line", row.get("line")),
            "book": row.get("book"), "odds": row.get("odds"),
            "odds_format": row.get("odds_format", "american"),
            "quote_timestamp": row.get("captured_at") or row.get("timestamp"),
            "model_probability": probability,
            "probability_status": "UNCALIBRATED" if probability is not None else "NOT_AVAILABLE",
            "break_even_probability": _number(row.get("break_even_probability")),
            "raw_ev_per_unit": ev, "classification": row.get("classification"),
            "decimal_price": decimal_price,
            "price_value_status": ("POSITIVE_RAW_EV_UNVERIFIED" if ev is not None and ev > 0 else "NONPOSITIVE_RAW_EV" if ev is not None else "EV_UNAVAILABLE"),
            "extreme_price_moneyline": extreme_price_moneyline,
            "price_freshness": row.get("price_freshness") or "NOT_ESTABLISHED_HERE",
            "is_alternate_line": bool(row.get("is_alternate_line")),
            "not_a_bet_instruction": True,
        }
        groups["all_markets"].append(candidate)
        if probability is not None and decimal_price is not None:
            if extreme_price_moneyline:
                groups["extreme_price_moneylines"].append(dict(
                    candidate, candidate_purpose="likely_winner_not_straight_bet",
                    exclusion_reason="Moneyline price is shorter than 1.10 decimal; retain as a likely outcome, but keep it out of the straight-bet candidate ranking.",
                ))
            else:
                groups["betting_candidates"].append(dict(
                    candidate, candidate_purpose="priced_betting_candidate",
                    ranking_basis="model_win_probability_descending_then_raw_ev; uncalibrated screening only",
                ))
        if market == "moneyline" and probability is not None:
            winner = dict(candidate, candidate_purpose="likely_winner",
                          ranking_basis="raw_model_win_probability_descending")
            groups["likely_winners"].append(winner)
            groups["parlay_legs"].append(dict(
                winner, candidate_purpose="parlay_leg",
                ranking_basis="raw_model_win_probability_descending; payout and correlation not evaluated",
            ))
            if probability < 0.5:
                groups["underdogs"].append(dict(
                    winner, candidate_purpose="underdog",
                    ranking_basis="raw_model_win_probability_ascending",
                ))
        groups["straight_bets"].append(dict(
            candidate, candidate_purpose="straight_bet",
            ranking_basis="raw_ev_per_unit_descending; unverified screening statistic",
        ))
        if market in {"total", "team_total_home", "team_total_away"}:
            groups["totals"].append(dict(
                candidate, candidate_purpose="total",
                ranking_basis="raw_ev_per_unit_descending; matchup review still required",
            ))
        if period in {"h1", "1h", "first_half"}:
            groups["first_half"].append(dict(
                candidate, candidate_purpose="first_half",
                ranking_basis="raw_ev_per_unit_descending; matchup review still required",
            ))

    groups["likely_winners"] = _best_quote_per_outcome(groups["likely_winners"])
    groups["parlay_legs"] = _best_quote_per_outcome(groups["parlay_legs"])
    groups["underdogs"] = _best_quote_per_outcome(groups["underdogs"])

    groups["likely_winners"].sort(
        key=lambda x: (x["model_probability"] is not None, x["model_probability"] if x["model_probability"] is not None else -1),
        reverse=True,
    )
    groups["parlay_legs"].sort(
        key=lambda x: (x["model_probability"] is not None, x["model_probability"] if x["model_probability"] is not None else -1),
        reverse=True,
    )
    groups["underdogs"].sort(key=lambda x: x["model_probability"] if x["model_probability"] is not None else 1)
    for name in ("straight_bets", "totals", "first_half"):
        groups[name].sort(
            key=lambda x: (x["raw_ev_per_unit"] is not None, x["raw_ev_per_unit"] if x["raw_ev_per_unit"] is not None else -float("inf")),
            reverse=True,
        )
    groups["betting_candidates"].sort(
        key=lambda x: (
            x["model_probability"] is not None,
            x["model_probability"] if x["model_probability"] is not None else -1,
            x["raw_ev_per_unit"] if x["raw_ev_per_unit"] is not None else -float("inf"),
        ), reverse=True,
    )
    groups["extreme_price_moneylines"].sort(
        key=lambda x: x["model_probability"] if x["model_probability"] is not None else -1,
        reverse=True,
    )
    groups["all_markets"].sort(
        key=lambda x: (x["raw_ev_per_unit"] is not None, x["raw_ev_per_unit"] if x["raw_ev_per_unit"] is not None else -float("inf")),
        reverse=True,
    )
    return groups

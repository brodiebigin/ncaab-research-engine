"""Daily orchestration using free-tier sources only; no paid wager feed.
Uses a validated same-season ratings cache for up to 7 days if Torvik temporarily blocks collection; age is always reported.
"""
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
import json
import math
import os
import re
import pandas as pd

from .config import DATA, REPORTS, TRACKER
from collectors.torvik import fetch_ratings, validate_ratings
from collectors.torvik_daily_archive import fetch_daily_archive, update_daily_archive
from collectors.torvik_factors import fetch_team_factors, validate_team_factors
from collectors.torvik_players import fetch_player_stats, validate_player_stats
from collectors.espn_player_box import fetch_player_profiles as fetch_espn_player_profiles, fetch_team_four_factors as fetch_espn_team_four_factors, load_team_four_factors_cache as load_espn_team_factors_cache, load_profile_cache as load_espn_profile_cache
from collectors.espn_injuries import fetch_injuries
from collectors.availability_changes import fetch_availability_changes
from collectors.investigative_research import build_investigative_research
from collectors.travel_context import fetch_travel_context
from .decision_engine import build_decision_ledger
from .alternate_candidates import rank_alternate_candidates
from .candidate_pool import build_candidate_pool
from .parlay_analysis import build_two_leg_parlay_candidates
from .analyst_review import build_analyst_review_queue, merge_analyst_review_queue, build_review_recommendation_events
from .recommendation_ledger import append_recommendation_events, build_legacy_recommendation_migration_audit
from .recommendation_performance import build_recommendation_performance
from collectors.hoopsapi import fetch_games, normalize_odds, filter_odds_rows_to_date
from collectors.therundown import fetch_odds as fetch_therundown_odds
from collectors.the_odds_api import fetch_odds as fetch_secondary_odds, fetch_alternate_odds
from collectors.odds_cache import load_same_day_odds, load_odds_attempt, save_odds_attempt
from collectors.playbook import (
    fetch_splits, load_splits_cache, save_splits_cache,
    load_splits_attempt, save_splits_attempt, sanitize_splits_error,
)
from collectors.ncaa import fetch_day, normalize_scoreboard
from collectors.espn_scoreboard import fetch_scoreboard, normalize_espn_scoreboard, is_complete_schedule_crosscheck
from collectors.espn_schedule_history import fetch_historical_espn_schedule, enrich_schedule_with_espn_venue
from collectors.espn_first_half import extract_first_half_scores_from_scoreboard, append_first_half_results
from collectors.ncaa_season import fetch_season_results
from collectors.market_history import append_and_compare
from collectors.market_quality import build_market_quality, market_quality_feed_status
from models.projection import build_team_lookup, build_factor_lookup, filter_factor_rows_to_rated_teams, project_game, project_game_v2, project_game_v3, grade_market_rows, _norm_team
from reports.render import render_report
from .settle import settle_all, performance_summary
from .backtest import (
    update_projection_history, evaluate_backtest, evaluate_market_probability_history,
    evaluate_first_half_market_probability_history, build_paired_market_probability_comparison,
    build_backtest_diagnostics, build_backtest_outliers, build_selective_winner_accuracy_diagnostics,
    build_chronological_winner_confidence_bands,
    evaluate_market_favorite_accuracy, build_paired_market_winner_comparison,
    build_identical_game_v1_v2_market_comparison, build_bet_selection_backtest,
    build_bet_selection_market_price_slices, build_chronological_selection_validation,
    build_market_result_match_audit, build_torvik_archive_settled_results,
    append_model_market_history, build_model_comparison, evaluate_v3_hca_neutral_experiment,
    build_hybrid_margin_total_backtest,
)
from .calibration import (
    build_calibration_diagnostics,
    build_period_aware_walk_forward_calibration_evaluation,
    build_moneyline_market_calibration_comparison,
    build_walk_forward_moneyline_market_comparison,
)
from .market_history_coverage import (
    build_market_history_coverage,
    build_missing_market_schedule_events,
    build_pregame_market_snapshot_depth,
)
from .clv import update_clv_all
from .model_market_clv import build_model_market_clv
from .feature_history import append_team_factor_snapshot
from .ratings_history import append_ratings_snapshot, evaluate_ratings_history_backtest, evaluate_torvik_daily_archive_backtest
from .historical_factor_ablation import evaluate_historical_four_factor_ablation
from collectors.player_minutes_backtest import (
    evaluate_player_minutes_walk_forward, build_player_minutes_error_slices,
)

# Opponents verified not to be NCAA Division I. Their ratings are intentionally
# not fabricated or borrowed from an NCAA-DI team. Sources are retained in reports.
NON_NCAA_D1_OPPONENTS = {
    "virginia lynchburg": {
        "classification": "NCCAA member (NCCAA Division I; not NCAA Division I)",
        "source": "https://thenccaa.org/stats.aspx?path=mbball&year=2026",
    },
    "mitchell": {
        "classification": "NCAA Division III",
        "source": "https://readthefield.com/colleges/mens-basketball/division/d3",
    },
    "st francis il": {
        "classification": "NAIA",
        "source": "https://gofightingsaints.com/sports/mens-basketball/schedule/2026-27",
    },
    "mission u": {
        "classification": "NAIA / NCCAA member (not NCAA Division I)",
        "source": "https://gopatriotathletics.com/news/2026/10/23/mission-mens-basketball-2026-2027-season-preview.aspx",
    },
    "north central mn": {
        "classification": "NCAA Division III",
        "source": "https://ncaaorg.s3.amazonaws.com/championships/sports/basketball/d3/men/2025-26D3MBB_PreChamps.pdf",
    },
    "jarvis christian": {
        "classification": "NAIA",
        "source": "https://www.naia.org/wp-content/uploads/2026/11/2026-Fall-Scholar-Athletes_Institution.pdf",
    },
    "wartburg": {
        "classification": "NCAA Division III",
        "source": "https://web3.ncaa.org/directory/orgDetail?id=750",
    },
    "augustana il": {
        "classification": "NCAA Division III",
        "source": "https://web3.ncaa.org/directory/orgDetail?id=40",
    },
    "christendom": {
        "classification": "USCAA member (not NCAA Division I)",
        "source": "https://www.christendom.edu/campus-life/christendom-crusaders/",
    },
    "york ny": {
        "classification": "NCAA Division III",
        "source": "https://ncaaorg.s3.amazonaws.com/governance/d3/ann_rprt/2025-26D3Gov_AnnualReport.pdf#page=57",
    },
    "warren wilson": {
        "classification": "NCAA Division III",
        "source": "https://ncaaorg.s3.amazonaws.com/governance/d3/ann_rprt/2025-26D3Gov_AnnualReport.pdf#page=57",
    },
    "welch": {
        "classification": "NCCAA Division II (not NCAA Division I)",
        "source": "https://s3.amazonaws.com/nccaa.sidearmsports.com/documents/2026/2/25/DII_MBB_Power_Ratings_2_25_26.pdf",
    },
    "west coast": {
        "classification": "NCCAA Division II (not NCAA Division I)",
        "source": "https://s3.amazonaws.com/nccaa.sidearmsports.com/documents/2026/2/25/DII_MBB_Power_Ratings_2_25_26.pdf",
    },
    "west coast baptist": {
        "classification": "NCCAA Division II (not NCAA Division I)",
        "source": "https://s3.amazonaws.com/nccaa.sidearmsports.com/documents/2026/2/25/DII_MBB_Power_Ratings_2_25_26.pdf",
    },
    "southern va": {
        "classification": "NCAA Division III",
        "source": "https://news.svu.edu/2016/southern-virginia-university-granted-full-ncaa-diii-membership-status/",
    },
    "southern virginia": {
        "classification": "NCAA Division III",
        "source": "https://news.svu.edu/2016/southern-virginia-university-granted-full-ncaa-diii-membership-status/",
    },
}


def non_ncaa_d1_classification(team_name):
    """Return verified non-NCAA-DI classification, or None when unresolved."""
    return NON_NCAA_D1_OPPONENTS.get(_norm_team(team_name))


def classify_missing_market_schedule_events(events: pd.DataFrame) -> pd.DataFrame:
    """Annotate only verified non-DI opponents; leave all other events unresolved."""
    result = events.copy()
    classification_columns = [
        "division_classification_status", "verified_non_d1_teams",
        "verified_non_d1_classifications", "classification_sources",
    ]
    if result.empty:
        for column in classification_columns:
            result[column] = pd.Series(dtype="string")
        return result

    def classify(row):
        known = []
        for field in ("home_team", "away_team"):
            value = row.get(field, "")
            team = "" if pd.isna(value) else str(value).strip()
            metadata = non_ncaa_d1_classification(team)
            if metadata:
                known.append((team, metadata))
        return pd.Series({
            "division_classification_status": (
                "VERIFIED_NON_NCAA_D1_OPPONENT" if known else "UNRESOLVED"
            ),
            "verified_non_d1_teams": "; ".join(team for team, _ in known),
            "verified_non_d1_classifications": "; ".join(
                metadata["classification"] for _, metadata in known
            ),
            "classification_sources": "; ".join(
                metadata["source"] for _, metadata in known
            ),
        })

    return pd.concat([result, result.apply(classify, axis=1)], axis=1)

def save_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")

def save_csv(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(path, index=False)


def load_player_stats_cache(meta_path: Path, cache_path: Path, season: int, now: datetime):
    """Load only validated, same-season player cache and preserve its true fetch time."""
    empty = pd.DataFrame()
    if not meta_path.exists() or not cache_path.exists():
        return empty, "ERROR", "cache unavailable", None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        fetched = datetime.fromisoformat(str(meta["fetched_at_utc"]).replace("Z", "+00:00"))
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        current = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        age_hours = (current.astimezone(timezone.utc) - fetched.astimezone(timezone.utc)).total_seconds() / 3600
        if int(meta.get("season", 0)) != int(season) or age_hours < 0 or age_hours > 168:
            return empty, "ERROR", "cache unavailable, wrong season, future-dated, or older than 7 days", None
        stats = validate_player_stats(pd.read_csv(cache_path))
        status = "CACHED" if age_hours <= 24 else "STALE_CACHE"
        detail = f"validated same-season cache aged {age_hours:.1f} hours."
        return stats, status, detail, fetched.astimezone(timezone.utc).isoformat()
    except Exception as exc:
        return empty, "ERROR", f"cache invalid: {str(exc)[:100]}", None

def unwrap_splits(rows):
    normalized = []
    for game in rows:
        base = {"game_id": game.get("gameId"), "date": game.get("startTime"),
                "home_team": game.get("homeTeamName"), "away_team": game.get("awayTeamName"),
                "source": "Playbook API aggregate splits"}
        for market, values in (game.get("splits") or {}).items():
            bets, money = values.get("bets") or {}, values.get("money") or {}
            # Playbook keys are already named homePercent/awayPercent/overPercent/
            # underPercent. Strip the suffix before looking up each side.
            side_keys = set(bets) | set(money)
            for key in sorted(side_keys):
                if not isinstance(key, str) or not key.endswith("Percent"):
                    continue
                side = key[:-7]
                ticket = bets.get(key)
                cash = money.get(key)
                try:
                    ticket = float(ticket) if ticket is not None else None
                    cash = float(cash) if cash is not None else None
                except (TypeError, ValueError):
                    ticket, cash = None, None
                gap = (cash-ticket) if cash is not None and ticket is not None else None
                normalized.append({
                    **base, "market": market, "side": side, "ticket_pct": ticket,
                    "money_pct": cash, "money_minus_ticket_pct": gap,
                    "books_used": (values.get("source") or {}).get("booksUsed"),
                    "signal_type": ("aggregate money-share lead" if gap >= 15 else
                                    "aggregate ticket-share lead" if gap <= -15 else "ordinary public split")
                                    if gap is not None else "split percentages unavailable",
                    "individual_large_wager_verified": False,
                })
    return normalized

def schedule_pair_match_ratio(ncaa_rows, espn_rows):
    if not ncaa_rows or not espn_rows:
        return 0.0
    ncaa_pairs = {
        frozenset((_norm_team(g.get("home_team", "")), _norm_team(g.get("away_team", ""))))
        for g in ncaa_rows
    }
    espn_pairs = {
        frozenset((_norm_team(g.get("home_team", "")), _norm_team(g.get("away_team", ""))))
        for g in espn_rows
    }
    denominator = min(len(ncaa_pairs), len(espn_pairs))
    return len(ncaa_pairs & espn_pairs) / denominator if denominator else 0.0


def merge_schedule_sources(ncaa_rows, espn_rows, require_complete=True):
    """Union schedule sources; historical archives may accept partial supplements."""
    if require_complete and not is_complete_schedule_crosscheck(len(ncaa_rows), len(espn_rows)):
        return list(ncaa_rows), 0
    if ncaa_rows and espn_rows and schedule_pair_match_ratio(ncaa_rows, espn_rows) < 0.85:
        return list(ncaa_rows), 0
    if not ncaa_rows and len(espn_rows) < 3:
        return [], 0
    merged = list(ncaa_rows)
    existing = {frozenset((_norm_team(g.get("home_team","")), _norm_team(g.get("away_team","")))) for g in merged}
    added = 0
    for g in espn_rows:
        pair = frozenset((_norm_team(g.get("home_team","")), _norm_team(g.get("away_team",""))))
        if pair in existing:
            continue
        merged.append({
            "game_id": f"espn:{g.get('espn_event_id')}",
            "date": g.get("date"), "tip_time": g.get("tip_time") or g.get("date"),
            "home_team": g.get("home_team"), "away_team": g.get("away_team"),
            "venue": g.get("venue"), "neutral_site": g.get("neutral_site"),
            "status": g.get("status"), "home_score": g.get("home_score"),
            "away_score": g.get("away_score"),
            "source": "ESPN public scoreboard; absent from NCAA daily feed",
        })
        existing.add(pair)
        added += 1
    return merged, added



def enrich_schedule_context(ncaa_rows, espn_rows):
    """Attach ESPN venue metadata to matching NCAA games without changing IDs/teams."""
    by_pair = {
        frozenset((_norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", "")))): row
        for row in espn_rows
    }
    enriched = []
    for source in ncaa_rows:
        row = dict(source)
        pair = frozenset((_norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))))
        other = by_pair.get(pair)
        if other:
            for field in ("venue", "venue_id", "venue_city", "venue_state", "venue_country", "neutral_site"):
                if row.get(field) in (None, "") and other.get(field) not in (None, ""):
                    row[field] = other[field]
            same_orientation = (
                _norm_team(row.get("home_team", "")) == _norm_team(other.get("home_team", ""))
                and _norm_team(row.get("away_team", "")) == _norm_team(other.get("away_team", ""))
            )
            reversed_orientation = (
                _norm_team(row.get("home_team", "")) == _norm_team(other.get("away_team", ""))
                and _norm_team(row.get("away_team", "")) == _norm_team(other.get("home_team", ""))
            )
            if same_orientation:
                row["home_team_espn_id"] = other.get("home_team_espn_id")
                row["away_team_espn_id"] = other.get("away_team_espn_id")
            elif reversed_orientation:
                row["home_team_espn_id"] = other.get("away_team_espn_id")
                row["away_team_espn_id"] = other.get("home_team_espn_id")
            row["venue_metadata_source"] = "ESPN public scoreboard cross-check"
        else:
            row["venue_metadata_source"] = "NOT_AVAILABLE"
        enriched.append(row)
    return enriched


def align_odds_rows_to_game(game, odds_rows):
    """Orient provider markets to the canonical schedule home/away teams."""
    target_home = _norm_team(game.get("home_team", ""))
    target_away = _norm_team(game.get("away_team", ""))
    aligned = []
    for source in odds_rows:
        source_home = _norm_team(source.get("home_team", ""))
        source_away = _norm_team(source.get("away_team", ""))
        if source_home == target_home and source_away == target_away:
            row = dict(source)
            # Keep downstream identifiers and report labels on the canonical NCAA schedule names.
            row["home_team"], row["away_team"] = game.get("home_team"), game.get("away_team")
            aligned.append(row)
            continue
        if source_home != target_away or source_away != target_home:
            continue
        row = dict(source)
        row["home_team"], row["away_team"] = game.get("home_team"), game.get("away_team")
        if row.get("market") in ("spread", "moneyline") and row.get("side") in ("home", "away"):
            row["side"] = "away" if row["side"] == "home" else "home"
        if row.get("market") == "spread":
            convention = str(row.get("line_convention", "home_handicap")).lower()
            if convention != "selected_side":
                try:
                    row["line"] = -float(row["line"])
                except (TypeError, ValueError):
                    continue
        elif row.get("market") == "team_total_home":
            row["market"] = "team_total_away"
        elif row.get("market") == "team_total_away":
            row["market"] = "team_total_home"
        aligned.append(row)
    return aligned


def _schedule_date_key(row):
    raw = str(row.get("date", "")).strip()
    try:
        try:
            parsed = datetime.strptime(raw, "%m/%d/%Y")
        except ValueError:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if parsed.tzinfo is not None:
            return parsed.astimezone(ZoneInfo("America/New_York")).date().isoformat()
        return parsed.date().isoformat()
    except (TypeError, ValueError, OverflowError):
        return raw


def build_odds_matchup_summary(odds_rows):
    """Group provider event IDs by Eastern date and normalized unordered team pair."""
    grouped = {}
    for row in odds_rows or []:
        home = _norm_team(row.get("home_team", ""))
        away = _norm_team(row.get("away_team", ""))
        if not home or not away or home == away:
            continue
        key = (_schedule_date_key(row), tuple(sorted((home, away))))
        group = grouped.setdefault(key, {
            "date": key[0],
            "home_team": row.get("home_team", ""),
            "away_team": row.get("away_team", ""),
            "provider_game_ids": set(),
            "provider_event_rows": 0,
            "orientations": set(),
        })
        game_id = row.get("game_id")
        if game_id is not None and not pd.isna(game_id):
            group["provider_game_ids"].add(str(game_id).strip())
        group["provider_event_rows"] += 1
        group["orientations"].add(f"{row.get('home_team', '')} @ {row.get('away_team', '')}")

    unique_matchups = []
    pair_to_ids = {}
    duplicate_matchups = []
    for key, group in grouped.items():
        ids = sorted(group["provider_game_ids"])
        pair_to_ids[key] = ids
        unique_matchups.append({
            "date": group["date"],
            "home_team": group["home_team"],
            "away_team": group["away_team"],
            "provider_game_ids": ";".join(ids),
            "provider_event_id_count": len(ids),
        })
        if len(ids) > 1:
            duplicate_matchups.append({
                "date": group["date"],
                "normalized_team_pair": " @ ".join(key[1]),
                "provider_game_ids": ";".join(ids),
                "provider_event_id_count": len(ids),
                "provider_event_rows": group["provider_event_rows"],
                "provider_orientations": " | ".join(sorted(group["orientations"])),
                "status": "DUPLICATE_PROVIDER_EVENT_IDS_SAME_MATCHUP",
            })
    return unique_matchups, pair_to_ids, duplicate_matchups


def canonicalize_odds_rows_to_schedule(odds_rows, schedule_rows, pair_to_ids):
    """Unify duplicate provider IDs and orient quotes to canonical schedule home/away."""
    schedule_candidates = {}
    for game in schedule_rows or []:
        key = (_schedule_date_key(game), tuple(sorted((
            _norm_team(game.get("home_team", "")), _norm_team(game.get("away_team", ""))
        ))))
        if all(key[1]):
            schedule_candidates.setdefault(key, []).append(game)
    # Never pick an arbitrary orientation when the canonical schedule itself
    # contains multiple rows for the same date/matchup.
    schedule_by_pair = {
        key: games[0] for key, games in schedule_candidates.items() if len(games) == 1
    }

    output = []
    for source in odds_rows or []:
        row = dict(source)
        key = (_schedule_date_key(row), tuple(sorted((
            _norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))
        ))))
        ids = pair_to_ids.get(key, [])
        if ids:
            provider_id = row.get("game_id")
            row["provider_game_id"] = str(provider_id).strip() if provider_id is not None else ""
            # One stable provider ID per date/matchup lets cross-book quality,
            # movement, and decision joins combine quotes split across duplicate IDs.
            row["game_id"] = ids[0]
        schedule_game = schedule_by_pair.get(key)
        if schedule_game:
            row["schedule_alignment_status"] = "UNIQUE_SCHEDULE_MATCHUP"
            output.extend(align_odds_rows_to_game(schedule_game, [row]))
        else:
            if key in schedule_candidates and len(schedule_candidates[key]) > 1:
                row["schedule_alignment_status"] = "AMBIGUOUS_SCHEDULE_MATCHUP"
            else:
                row["schedule_alignment_status"] = "NO_SCHEDULE_MATCHUP"
            output.append(row)
    return output


def has_valid_final_score(row):
    """A basketball final requires two finite, positive team scores."""
    try:
        home = float(row.get("home_score"))
        away = float(row.get("away_score"))
    except (TypeError, ValueError):
        return False
    return math.isfinite(home) and math.isfinite(away) and home > 0 and away > 0


def merge_schedule_history(*row_groups):
    """Merge snapshots by ID, then collapse cross-source duplicate games by date/team pair."""
    by_id = {}
    for rows in row_groups:
        for source in rows:
            row = dict(source)
            if "final" in str(row.get("status", "")).lower() and not has_valid_final_score(row):
                row["status"] = "RESULT_UNVERIFIED_SCORE"
            game_id = row.get("game_id")
            if game_id is None or pd.isna(game_id):
                continue
            key = str(game_id).strip()
            if key.endswith(".0") and key[:-2].isdigit():
                key = key[:-2]
            previous = by_id.get(key)
            if previous is None:
                by_id[key] = row
                continue
            old_final = "final" in str(previous.get("status", "")).lower()
            new_final = "final" in str(row.get("status", "")).lower()
            old_scores = has_valid_final_score(previous)
            new_scores = has_valid_final_score(row)
            if old_final and old_scores and not (new_final and new_scores):
                continue
            if (new_final and new_scores) or (new_scores and not old_scores) or (not old_final and not new_final):
                by_id[key] = row

    by_pair_date = {}
    unpaired_rows = []
    for row in by_id.values():
        home = _norm_team(row.get("home_team", ""))
        away = _norm_team(row.get("away_team", ""))
        if not home or not away:
            unpaired_rows.append(row)
            continue
        key = (_schedule_date_key(row), tuple(sorted((home, away))))
        by_pair_date.setdefault(key, []).append(row)

    merged = list(unpaired_rows)
    for rows in by_pair_date.values():
        canonical = [r for r in rows if not str(r.get("game_id", "")).startswith("espn:")]
        chosen = canonical[0] if canonical else rows[0]
        final_rows = [r for r in rows if "final" in str(r.get("status", "")).lower()
                      and has_valid_final_score(r)]
        merged_row = dict(chosen)
        # Fill blank metadata from the other feed without changing canonical teams/ID.
        for row in rows:
            for field, value in row.items():
                if field not in merged_row or pd.isna(merged_row.get(field)) or merged_row.get(field) == "":
                    merged_row[field] = value
        if final_rows:
            ncaa_final_rows = [r for r in final_rows if not str(r.get("game_id", "")).startswith("espn:")]
            final_row = (ncaa_final_rows or final_rows)[-1]
            merged_row["status"] = final_row.get("status")
            if _norm_team(final_row.get("home_team", "")) == _norm_team(merged_row.get("home_team", "")):
                merged_row["home_score"] = final_row.get("home_score")
                merged_row["away_score"] = final_row.get("away_score")
            else:
                merged_row["home_score"] = final_row.get("away_score")
                merged_row["away_score"] = final_row.get("home_score")
        ids = []
        for row in rows:
            value = str(row.get("game_id", "")).strip()
            if value and value != str(chosen.get("game_id", "")).strip() and value not in ids:
                ids.append(value)
        merged_row["alternate_game_ids"] = ";".join(ids)
        merged.append(merged_row)
    return merged


def is_pregame_game(game: dict, now_utc: datetime) -> bool:
    """Reject live, final, or already-tipped games from pregame EV/backtest samples."""
    status_value = str(game.get("status", "")).strip().lower()
    if any(token in status_value for token in ("live", "in progress", "final", "completed", "unverified")):
        return False
    date_value = str(game.get("date", "")).strip()
    tip_value = str(game.get("tip_time", "")).strip()
    if not date_value or not tip_value:
        return False
    try:
        # NCAA feed convention: MM/DD/YYYY and '6:00 PM ET'.
        if " ET" in tip_value.upper():
            clock = tip_value.upper().replace(" ET", "")
            try:
                slate_day = datetime.strptime(date_value, "%m/%d/%Y").date()
            except ValueError:
                slate_day = datetime.fromisoformat(date_value[:10]).date()
            local_naive = datetime.strptime(f"{slate_day.isoformat()} {clock}", "%Y-%m-%d %I:%M %p")
            tip_utc = local_naive.replace(tzinfo=ZoneInfo("America/New_York")).astimezone(timezone.utc)
        else:
            # ESPN fallback may provide an ISO timestamp.
            raw = tip_value.replace("Z", "+00:00")
            tip_utc = datetime.fromisoformat(raw)
            if tip_utc.tzinfo is None:
                tip_utc = tip_utc.replace(tzinfo=timezone.utc)
            tip_utc = tip_utc.astimezone(timezone.utc)
        return now_utc < tip_utc
    except (TypeError, ValueError, OverflowError):
        return False


def filter_split_rows_to_date(rows, target_date, timezone_name="America/New_York"):
    """Keep aggregate betting splits only for the requested local slate date."""
    zone = ZoneInfo(timezone_name)
    filtered = []
    for row in rows:
        raw = row.get("date")
        if raw is None or pd.isna(raw) or not str(raw).strip():
            continue
        try:
            parsed = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=zone)
            if parsed.astimezone(zone).date() == target_date:
                filtered.append(row)
        except (TypeError, ValueError, OverflowError):
            continue
    return filtered


def add_odds_observation_timestamps(rows, observed_at):
    """Add engine-observation time only when provider and observation times are absent."""
    prepared = []
    for source in rows or []:
        row = dict(source)
        captured = row.get("captured_at")
        observed = row.get("observed_at")
        captured_missing = captured is None or pd.isna(captured) or not str(captured).strip()
        observed_missing = observed is None or pd.isna(observed) or not str(observed).strip()
        if captured_missing and observed_missing and observed_at is not None:
            row["observed_at"] = observed_at
        prepared.append(row)
    return prepared


def has_fresh_provider_quotes(rows, now, max_age_minutes=45):
    """True only when at least one quote has a valid provider timestamp inside the freshness window."""
    current = pd.Timestamp(now)
    if current.tzinfo is None:
        current = current.tz_localize("UTC")
    else:
        current = current.tz_convert("UTC")
    for row in rows or []:
        raw = row.get("captured_at")
        if raw is None or not str(raw).strip():
            continue
        captured = pd.to_datetime(raw, utc=True, errors="coerce")
        if pd.isna(captured):
            continue
        age_minutes = (current - captured).total_seconds() / 60.0
        if 0 <= age_minutes <= max_age_minutes:
            return True
    return False


def filter_cached_odds_to_slate(cached, target_slate_date):
    """Return cached rows only when the cache actually contains the requested Eastern slate date."""
    if not cached:
        return None
    rows = filter_odds_rows_to_date(cached.get("rows", []), target_slate_date)
    return rows if rows else None


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    TRACKER.mkdir(parents=True, exist_ok=True)
    # Create the append-only recommendation ledger schema on first run; daily
    # model collection does not invent analyst picks or silently fill outcomes.
    append_recommendation_events(TRACKER / "recommendation_events.csv", [])
    now = datetime.now(timezone.utc)
    slate_date = now.astimezone(ZoneInfo("America/New_York")).date()
    season = slate_date.year + (1 if slate_date.month >= 7 else 0)
    status, projections, evaluations = [], [], []
    schedule_rows, odds_rows, split_rows, movement = [], [], [], []
    espn_schedule_rows = []
    ncaa_schedule_rows = []
    availability_rows = []
    espn_payload = None
    prior_espn_payload = None

    try:
        ratings = fetch_ratings(season)
        ratings.to_csv(DATA / "team_stats.csv", index=False)
        save_json(DATA / "team_stats_meta.json", {"season":season,"fetched_at_utc":now.isoformat(),"source":f"https://barttorvik.com/{season}_team_results.csv"})
        lookup = build_team_lookup(ratings)
        status.append({"feed":"Bart Torvik ratings","status":"OK","rows":len(ratings),"detail":f"season {season}; public adjusted efficiency CSV"})
    except Exception as exc:
        lookup = {}
        meta_path = DATA / "team_stats_meta.json"
        cache_path = DATA / "team_stats.csv"
        if meta_path.exists() and cache_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                fetched = datetime.fromisoformat(meta["fetched_at_utc"].replace("Z","+00:00"))
                age_hours = (now - fetched).total_seconds() / 3600
                if int(meta.get("season", 0)) == season and 0 <= age_hours <= 168:
                    ratings = pd.read_csv(cache_path)
                    ratings = validate_ratings(ratings)
                    lookup = build_team_lookup(ratings)
                    cache_status = "CACHED" if age_hours <= 24 else "STALE_CACHE"
                    freshness_note = "within the 24-hour freshness window" if age_hours <= 24 else "older than 24 hours; treat projections as stale"
                    status.append({"feed":"Bart Torvik ratings","status":cache_status,"rows":len(ratings),"detail":f"Live request failed ({str(exc)[:90]}); validated same-season cache aged {age_hours:.1f} hours, {freshness_note}."})
                else:
                    status.append({"feed":"Bart Torvik ratings","status":"ERROR","rows":0,"detail":f"Live request failed and cache is unavailable or older than 7 days (age {age_hours:.1f} hours)"})
            except Exception as cache_exc:
                status.append({"feed":"Bart Torvik ratings","status":"ERROR","rows":0,"detail":f"Live request failed; cache invalid: {str(cache_exc)[:120]}"})
        else:
            status.append({"feed":"Bart Torvik ratings","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    # Preserve the exact observation time of each validated adjusted-ratings export.
    # A cached export keeps its original fetched_at_utc instead of being relabeled as fresh.
    ratings_observed_at = now.isoformat()
    ratings_meta_path = DATA / "team_stats_meta.json"
    if ratings_meta_path.exists():
        try:
            ratings_meta = json.loads(ratings_meta_path.read_text(encoding="utf-8"))
            ratings_observed_at = ratings_meta.get("fetched_at_utc", ratings_observed_at)
        except Exception:
            pass
    if lookup:
        try:
            ratings_history = append_ratings_snapshot(
                DATA / "ratings_history.csv", season, ratings_observed_at, ratings
            )
            status.append({
                "feed": "Timestamped adjusted-ratings history",
                "status": "OK",
                "rows": len(ratings_history),
                "detail": (
                    f"Append-only archive contains {len(ratings_history)} team snapshots; "
                    f"source observation {ratings_observed_at}; historical joins must use "
                    "the latest snapshot strictly before game tip."
                ),
            })
        except Exception as ratings_history_exc:
            status.append({
                "feed": "Timestamped adjusted-ratings history",
                "status": "ERROR",
                "rows": 0,
                "detail": f"Could not persist ratings snapshot: {str(ratings_history_exc)[:180]}",
            })
    else:
        status.append({
            "feed": "Timestamped adjusted-ratings history",
            "status": "BLOCKED",
            "rows": 0,
            "detail": "No validated ratings lookup was available; no snapshot was written.",
        })

    factors_lookup = {}
    factors_fetched_at = now.isoformat()
    try:
        team_factors = fetch_team_factors(season)
        factors_fetched_at = now.isoformat()
        team_factors.to_csv(DATA / "team_factors.csv", index=False)
        save_json(DATA / "team_factors_meta.json", {
            "season": season, "fetched_at_utc": now.isoformat(),
            "source": f"https://barttorvik.com/{season}_fffinal.csv",
        })
        factors_status = "OK"
        factors_detail = "Free public Bart Torvik Four Factors export; team-season descriptive stats, not a V1 model adjustment."
    except Exception as exc:
        factors_meta_path = DATA / "team_factors_meta.json"
        factors_cache_path = DATA / "team_factors.csv"
        factors_detail = f"Live request failed: {str(exc)[:100]}"
        if factors_meta_path.exists() and factors_cache_path.exists():
            try:
                meta = json.loads(factors_meta_path.read_text(encoding="utf-8"))
                fetched = datetime.fromisoformat(meta["fetched_at_utc"].replace("Z", "+00:00"))
                factors_fetched_at = meta["fetched_at_utc"]
                age_hours = (now - fetched).total_seconds() / 3600
                if int(meta.get("season", 0)) == season and 0 <= age_hours <= 168:
                    team_factors = validate_team_factors(pd.read_csv(factors_cache_path))
                    factors_status = "CACHED" if age_hours <= 24 else "STALE_CACHE"
                    factors_detail += f"; validated same-season cache aged {age_hours:.1f} hours."
                else:
                    team_factors = pd.DataFrame()
                    factors_status = "ERROR"
                    factors_detail += "; cache unavailable, wrong season, or older than 7 days."
            except Exception as cache_exc:
                team_factors = pd.DataFrame()
                factors_status = "ERROR"
                factors_detail += f"; cache invalid: {str(cache_exc)[:100]}"
        else:
            team_factors = pd.DataFrame()
            factors_status = "ERROR"
    if team_factors.empty or factors_status == "STALE_CACHE":
        try:
            try:
                espn_team_factors, espn_factors_meta = fetch_espn_team_four_factors(
                    season, now=now, max_age_hours=48.0, minimum_games=2,
                    raw_cache_path=DATA / "espn_team_box_history.csv",
                )
                # Preserve the full source cache before limiting the model input to D-I.
                save_csv(DATA / "espn_team_factors.csv", espn_team_factors.to_dict("records"))
                save_json(DATA / "espn_team_factors_meta.json", espn_factors_meta)
                factors_status = "ESPN_TEAM_BOX_FALLBACK"
            except Exception as live_espn_exc:
                espn_team_factors, espn_factors_meta = load_espn_team_factors_cache(
                    DATA / "espn_team_factors_meta.json",
                    DATA / "espn_team_factors.csv",
                    season, now=now, max_age_hours=48.0, minimum_rows=300,
                )
                factors_status = "ESPN_TEAM_BOX_CACHED"
                factors_detail += (
                    f"; live ESPN refresh unavailable ({str(live_espn_exc)[:100]}); "
                    f"reused same-season ESPN cache aged {espn_factors_meta['cache_age_hours']:.1f}h."
                )
            # ESPN's season file also contains non-D-I opponents. Keep only
            # teams represented in the validated D-I ratings universe before
            # alias checks, history writes, or model joins.
            espn_team_factors = pd.DataFrame(filter_factor_rows_to_rated_teams(
                espn_team_factors.to_dict("records"), lookup
            ))
            espn_team_factors = validate_team_factors(
                espn_team_factors, minimum_rows=300
            )
            team_factors = espn_team_factors
            espn_factors_meta["rated_d1_factor_team_rows"] = int(len(team_factors))
            espn_factors_meta["rated_d1_team_coverage_pct"] = round(
                100.0 * len(team_factors) / max(1, ratings["team"].nunique()), 2
            )
            factors_fetched_at = espn_factors_meta["source_updated_at_utc"]
            source_age_hours = espn_factors_meta.get(
                "cache_age_hours", espn_factors_meta.get("freshness_age_hours")
            )
            factors_detail += (
                f"; using ESPN/SportsDataverse team-game box-score Four Factors, "
                f"source asset age {source_age_hours:.1f}h, "
                f"{espn_factors_meta['paired_team_games']} paired games, "
                f"{espn_factors_meta['rated_d1_factor_team_rows']} rated D-I teams "
                f"({espn_factors_meta['rated_d1_team_coverage_pct']:.1f}% coverage), "
                f"minimum {espn_factors_meta['minimum_games']} games/team; "
                "early-season effects are shrunk by sample size."
            )
            save_json(DATA / "espn_team_factors_meta.json", espn_factors_meta)
        except Exception as espn_factor_exc:
            factors_detail += (
                f"; ESPN team-box fallback/cache unavailable: {str(espn_factor_exc)[:140]}"
            )
    if not team_factors.empty:
        try:
            factors_lookup = build_factor_lookup(team_factors.to_dict("records"))
        except ValueError as exc:
            factors_lookup = {}
            factors_status = "ERROR"
            factors_detail += f"; team alias collision: {str(exc)[:160]}"
    status.append({
        "feed": "Team Four Factors",
        "status": factors_status,
        "rows": len(team_factors),
        "detail": factors_detail,
    })
    try:
        factor_history = append_team_factor_snapshot(
            DATA / "team_factors_history.csv", season, factors_fetched_at, team_factors
        )
        target_observation = pd.to_datetime(factors_fetched_at, utc=True, errors="coerce")
        history_observations = pd.to_datetime(
            factor_history.get("observed_at_utc", pd.Series(dtype="string")),
            format="mixed", utc=True, errors="coerce",
        )
        history_seasons = pd.to_numeric(
            factor_history.get("season", pd.Series(dtype="float64")), errors="coerce"
        )
        current_snapshot_rows = int((
            history_seasons.eq(int(season))
            & history_observations.eq(target_observation)
        ).sum()) if not factor_history.empty and pd.notna(target_observation) else 0
        expected_snapshot_rows = int(len(team_factors))
        history_snapshot_status = (
            "OK" if current_snapshot_rows == expected_snapshot_rows and expected_snapshot_rows > 0
            else "PARTIAL"
        )
        status.append({
            "feed": "Four Factors timestamped feature history",
            "status": history_snapshot_status,
            "rows": current_snapshot_rows,
            "detail": (
                f"Current source snapshot {current_snapshot_rows}/{expected_snapshot_rows} teams; "
                f"append-only archive {len(factor_history)} rows; source observation {factors_fetched_at}; "
                "downstream joins must use only snapshots strictly before game tip."
            ),
        })
    except Exception as exc:
        status.append({
            "feed": "Four Factors timestamped feature history",
            "status": "ERROR",
            "rows": 0,
            "detail": f"Feature snapshot could not be archived: {str(exc)[:160]}",
        })

    player_lookup = {}
    player_box_history = pd.DataFrame()
    player_box_log_status = "NOT_AVAILABLE_NO_LIVE_ESPN_PLAYER_BOX"
    player_data_fetched_at = now.isoformat()
    player_source = "BART_TORVIK"
    try:
        player_stats = fetch_player_stats(season)
        player_stats.to_csv(DATA / "player_stats.csv", index=False)
        save_json(DATA / "player_stats_meta.json", {
            "season": season, "fetched_at_utc": now.isoformat(),
            "source": f"https://barttorvik.com/getadvstats.php?year={season}&csv=1",
        })
        player_status = "OK"
        player_detail = "Free public Bart Torvik player-season role/impact profile; not an injury report or expected-minutes projection."
    except Exception as torvik_exc:
        torvik_meta_path = DATA / "player_stats_meta.json"
        torvik_cache_path = DATA / "player_stats.csv"
        torvik_cache, torvik_cache_status, torvik_cache_detail, torvik_cached_at = load_player_stats_cache(
            torvik_meta_path, torvik_cache_path, season, now
        )
        if not torvik_cache.empty and torvik_cache_status == "CACHED":
            player_stats = torvik_cache
            player_status = torvik_cache_status
            player_detail = f"Torvik live request failed: {str(torvik_exc)[:100]}; using {torvik_cache_detail}"
            if torvik_cached_at:
                player_data_fetched_at = torvik_cached_at
        else:
            try:
                player_stats, espn_meta, player_box_history = fetch_espn_player_profiles(
                    season, now=now, return_game_logs=True
                )
                save_csv(DATA / "espn_player_profiles.csv", player_stats.to_dict("records"))
                save_json(DATA / "espn_player_profiles_meta.json", espn_meta)
                player_status = (
                    "ESPN_FALLBACK_OK" if espn_meta["freshness_age_hours"] <= 24 else "STALE_CACHE"
                )
                player_source = "ESPN_SPORTSDAVERSE"
                player_box_log_status = espn_meta.get("completed_player_game_log_status", "UNKNOWN")
                player_data_fetched_at = espn_meta["source_updated_at_utc"]
                player_detail = (
                    f"Torvik player feed unavailable: {str(torvik_exc)[:90]}; "
                    f"using ESPN player-game boxes mirrored by SportsDataverse, "
                    f"asset age {espn_meta['freshness_age_hours']:.1f}h, "
                    f"{espn_meta['source_rows']} player rows, {espn_meta['team_box_source_rows']} team rows, "
                    f"{espn_meta['team_box_match_rate']:.1%} team-game join / {espn_meta['profile_rows']} profiles; usage quality "
                    f"valid={espn_meta['usage_quality_counts'].get('VALID', 0)}, "
                    f"low_sample={espn_meta['usage_quality_counts'].get('LOW_SAMPLE', 0)}, "
                    f"out_of_range={espn_meta['usage_quality_counts'].get('OUT_OF_RANGE', 0)}, "
                    f"unavailable={espn_meta['usage_quality_counts'].get('UNAVAILABLE', 0)}. "
                    "CC BY 4.0; usage estimates use matched team-box totals; unstable percentages are withheld and per-40 use volume retained; BPM and offensive rating unavailable."
                )
            except Exception as espn_exc:
                espn_cache, espn_cache_status, espn_cache_detail, espn_cached_at = load_espn_profile_cache(
                    DATA / "espn_player_profiles_meta.json",
                    DATA / "espn_player_profiles.csv",
                    season, now,
                )
                espn_cache_is_newer = False
                if not espn_cache.empty:
                    if torvik_cache.empty or not torvik_cached_at:
                        espn_cache_is_newer = True
                    elif espn_cached_at:
                        espn_cache_is_newer = (
                            pd.to_datetime(espn_cached_at, utc=True)
                            >= pd.to_datetime(torvik_cached_at, utc=True)
                        )
                if espn_cache_is_newer:
                    player_stats = espn_cache
                    player_status = espn_cache_status
                    player_source = "ESPN_SPORTSDAVERSE"
                    player_data_fetched_at = espn_cached_at or now.isoformat()
                    player_detail = (
                        f"Torvik live/cache unavailable: {str(torvik_exc)[:80]}; "
                        f"ESPN live unavailable: {str(espn_exc)[:80]}; {espn_cache_detail}"
                    )
                elif not torvik_cache.empty:
                    player_stats = torvik_cache
                    player_status = "STALE_CACHE"
                    player_data_fetched_at = torvik_cached_at or now.isoformat()
                    player_detail = (
                        f"Torvik live request failed: {str(torvik_exc)[:80]}; "
                        f"ESPN live/cache unavailable or older: {str(espn_exc)[:80]}; "
                        f"using stale Torvik cache ({torvik_cache_detail})"
                    )
                elif not espn_cache.empty:
                    player_stats = espn_cache
                    player_status = espn_cache_status
                    player_source = "ESPN_SPORTSDAVERSE"
                    player_data_fetched_at = espn_cached_at or now.isoformat()
                    player_detail = (
                        f"Torvik unavailable: {str(torvik_exc)[:80]}; "
                        f"ESPN live unavailable: {str(espn_exc)[:80]}; {espn_cache_detail}"
                    )
                else:
                    player_stats = pd.DataFrame()
                    player_status = "ERROR"
                    player_source = "NONE"
                    player_detail = (
                        f"Torvik unavailable: {str(torvik_exc)[:80]}; "
                        f"ESPN player-box fallback unavailable: {str(espn_exc)[:100]}; "
                        f"{torvik_cache_detail}; {espn_cache_detail}"
                    )
    if not player_stats.empty:
        player_lookup = {}
        for row in player_stats.to_dict("records"):
            team_key = _norm_team(row.get("team"))
            name_key = re.sub(r"[^a-z0-9]+", " ", str(row.get("player_name") or "").lower()).strip()
            if team_key and name_key:
                row["_profile_source_status"] = player_status
                row["_profile_source"] = player_source
                row["_profile_fetched_at_utc"] = player_data_fetched_at
                player_lookup[(team_key, name_key)] = row
            if player_source == "ESPN_SPORTSDAVERSE" and row.get("player_id") and row.get("team_id"):
                player_lookup[("espn_id", str(row["player_id"]), str(row["team_id"]))] = row
    status.append({
        "feed": "Player-season profiles (Torvik primary; ESPN/SportsDataverse fallback)",
        "status": player_status,
        "rows": len(player_stats),
        "detail": player_detail,
    })
    try:
        player_minutes_detail, player_minutes_summary = evaluate_player_minutes_walk_forward(
            player_box_history
        )
        player_minutes_detail.to_csv(
            REPORTS / "player_minutes_walk_forward_results.csv", index=False
        )
        player_minutes_summary.to_csv(
            REPORTS / "player_minutes_walk_forward_summary.csv", index=False
        )
        player_minutes_slices = build_player_minutes_error_slices(
            player_minutes_detail
        )
        player_minutes_slices.to_csv(
            REPORTS / "player_minutes_walk_forward_slices.csv", index=False
        )
        if player_minutes_summary.empty:
            player_minutes_status = "NO_RAW_PLAYER_GAME_LOG"
            player_minutes_description = (
                f"No verified completed ESPN player-game log was available "
                f"({player_box_log_status}); season/profile averages are not treated "
                "as historical game-level forecasts."
            )
        else:
            player_minutes_status = (
                "INSUFFICIENT_SAMPLE"
                if player_minutes_summary["status"].eq("INSUFFICIENT_SAMPLE").any()
                else "EXPLORATORY_EVALUATION_ONLY"
            )
            player_minutes_description = (
                f"{len(player_minutes_detail)} player-game forecasts; "
                f"{player_minutes_detail['athlete_id'].nunique()} players and "
                f"{player_minutes_detail['game_id'].nunique()} target games; "
                f"{len(player_minutes_slices)} error slices exported. "
                + "; ".join(
                    f"{row.baseline}: MAE={row.mae_minutes} min, "
                    f"bias={row.bias_minutes} min"
                    for row in player_minutes_summary.itertuples()
                )
                + ". Strict prior Eastern game-date cutoff excludes same-day/future "
                "games; provider logs are not timestamped historical snapshots. "
                "Exploratory only; no expected-minutes or injury adjustment."
            )
    except Exception as exc:
        player_minutes_detail = pd.DataFrame()
        player_minutes_summary = pd.DataFrame()
        player_minutes_status = "ERROR"
        player_minutes_description = f"Player-minute diagnostic failed closed: {str(exc)[:180]}"
    status.append({
        "feed": "Player-minute walk-forward diagnostics",
        "status": player_minutes_status,
        "rows": len(player_minutes_detail),
        "detail": player_minutes_description,
    })

    try:
        payload = fetch_day(slate_date.year, slate_date.month, slate_date.day)
        save_json(DATA / "raw" / "ncaa_scoreboard.json", payload)
        schedule_rows = normalize_scoreboard(payload)
        ncaa_schedule_rows = list(schedule_rows)
        save_csv(DATA / "schedule.csv", schedule_rows)
        status.append({"feed":"NCAA D-I schedule","status":"OK" if schedule_rows else "CHECK","rows":len(schedule_rows),"detail":"NCAA.com daily scoreboard; cross-check against sportsbook odds coverage"})
    except Exception as exc:
        status.append({"feed":"NCAA D-I schedule","status":"ERROR","rows":0,"detail":str(exc)[:220]})

    try:
        espn_payload = fetch_scoreboard(slate_date.year, slate_date.month, slate_date.day)
        save_json(DATA / "raw" / "espn_scoreboard.json", espn_payload)
        espn_schedule_rows = normalize_espn_scoreboard(espn_payload)
        save_csv(DATA / "espn_schedule.csv", espn_schedule_rows)
        status.append({"feed":"ESPN independent schedule cross-check","status":"OK" if is_complete_schedule_crosscheck(len(ncaa_schedule_rows), len(espn_schedule_rows)) else ("PARTIAL" if espn_schedule_rows else "CHECK"),"rows":len(espn_schedule_rows),"detail":"Independent public scoreboard; partial results do not establish full-slate coverage and are not merged."})
    except Exception as exc:
        status.append({"feed":"ESPN independent schedule cross-check","status":"ERROR","rows":0,"detail":f"Independent schedule cross-check unavailable: {str(exc)[:180]}"})

    # Merge the two independent feeds; preserve NCAA IDs where available.
    if espn_schedule_rows:
        source_complete = is_complete_schedule_crosscheck(len(ncaa_schedule_rows), len(espn_schedule_rows))
        if source_complete:
            schedule_rows, espn_only_added = merge_schedule_sources(ncaa_schedule_rows, espn_schedule_rows)
            save_csv(DATA / "schedule.csv", schedule_rows)
            status.append({
                "feed":"Merged NCAA + ESPN schedule",
                "status":"OK" if espn_only_added == 0 else "CHECK",
                "rows":len(schedule_rows),
                "detail":f"Secondary feed met the completeness threshold; retained all NCAA rows and added {espn_only_added} ESPN-only matchups.",
            })
        else:
            schedule_rows = list(ncaa_schedule_rows)
            status.append({
                "feed":"Merged NCAA + ESPN schedule",
                "status":"PARTIAL_NOT_MERGED",
                "rows":len(schedule_rows),
                "detail":f"ESPN returned {len(espn_schedule_rows)} games versus {len(ncaa_schedule_rows)} NCAA games; secondary feed failed completeness threshold and was not allowed to expand the canonical slate.",
            })

    # Enrich the canonical live slate with ESPN venue/neutral-site metadata
    # before projections and market evaluation; never silently default a neutral game to home.
    if schedule_rows and espn_schedule_rows:
        schedule_rows = enrich_schedule_context(schedule_rows, espn_schedule_rows)
        save_csv(DATA / "schedule.csv", schedule_rows)
        venue_matched = sum(row.get("venue_metadata_source") == "ESPN public scoreboard cross-check" for row in schedule_rows)
        neutral_known = sum(row.get("neutral_site") not in (None, "") for row in schedule_rows)
        status.append({
            "feed": "Live schedule venue and neutral-site enrichment",
            "status": "OK" if neutral_known == len(schedule_rows) else "PARTIAL",
            "rows": venue_matched,
            "detail": f"ESPN venue metadata matched {venue_matched}/{len(schedule_rows)} games; neutral-site status known for {neutral_known}/{len(schedule_rows)}. Unknown status remains unknown.",
        })

    # Always preserve today's schedule, even if yesterday's scoreboard request fails.
    history_path = DATA / "schedule_history.csv"
    historical_rows = []
    if history_path.exists():
        try:
            prior_history = pd.read_csv(history_path).to_dict("records")
        except Exception:
            prior_history = []
            status.append({"feed":"NCAA results archive","status":"CHECK","rows":0,"detail":"Existing history file could not be read; rebuilding from available scoreboards."})
    else:
        prior_history = []
    yesterday = slate_date - timedelta(days=1)
    try:
        prior_payload = fetch_day(yesterday.year, yesterday.month, yesterday.day)
        historical_rows = normalize_scoreboard(prior_payload)
        status.append({"feed":"NCAA prior-day results archive","status":"OK" if historical_rows else "CHECK","rows":len(historical_rows),"detail":f"Fetched previous calendar day's scoreboard ({yesterday.isoformat()}) for delayed wager settlement."})
    except Exception as exc:
        status.append({"feed":"NCAA prior-day results archive","status":"ERROR","rows":0,"detail":f"Prior-day scores unavailable; current slate will still be archived: {str(exc)[:180]}"})
    # Backfill prior-day ESPN-only finals as well as NCAA results.
    try:
        prior_espn_payload = fetch_scoreboard(yesterday.year, yesterday.month, yesterday.day)
        prior_espn_rows = normalize_espn_scoreboard(prior_espn_payload)
        ncaa_prior_rows = list(historical_rows)
        prior_pair_ratio = schedule_pair_match_ratio(ncaa_prior_rows, prior_espn_rows)
        historical_rows, prior_espn_added = merge_schedule_sources(ncaa_prior_rows, prior_espn_rows, require_complete=False)
        prior_merge_status = "OK" if not prior_espn_rows or prior_pair_ratio >= 0.85 else "PARTIAL_NOT_MERGED"
        status.append({"feed":"ESPN prior-day results archive","status":prior_merge_status,"rows":len(prior_espn_rows),"detail":f"Fetched prior-day ESPN results; pair-match ratio {prior_pair_ratio:.0%}; added {prior_espn_added} ESPN-only games to the results archive."})
    except Exception as exc:
        status.append({"feed":"ESPN prior-day results archive","status":"ERROR","rows":0,"detail":f"Prior-day ESPN results unavailable: {str(exc)[:160]}"})
    # First-half archive uses explicit ESPN scoreboard competitor period scores.
    # It never infers halftime from final scores and records changed scores as
    # new observations rather than overwriting earlier archive rows.
    try:
        first_half_rows = []
        for scoreboard_payload in (espn_payload, prior_espn_payload):
            if isinstance(scoreboard_payload, dict):
                first_half_rows.extend(
                    extract_first_half_scores_from_scoreboard(scoreboard_payload)
                )
        archive_result = append_first_half_results(
            DATA / "first_half_history_v2.csv", first_half_rows, now.isoformat()
        )
        status.append({
            "feed": "ESPN first-half results archive",
            "status": (
                "OK" if archive_result["appended"] or archive_result["total_observations"]
                else "NO_VERIFIED_PERIOD_DATA"
            ),
            "rows": archive_result["appended"],
            "detail": (
                f"Appended {archive_result['appended']} verified period-1 halftime observations; "
                f"{archive_result['total_observations']} total observations. "
                "Only completed games with explicit periods 1 and 2 for both teams are archived; period 1 alone is the halftime score. "
                "Identical repeats are ignored and score corrections "
                "are retained as new observations."
            ),
        })
    except Exception as exc:
        status.append({
            "feed": "ESPN first-half results archive",
            "status": "ERROR",
            "rows": 0,
            "detail": f"First-half collection failed without affecting full-game results: {str(exc)[:180]}",
        })

    # Full-season NCAA game log supplies current-season comparable-opponent evidence.
    # Cache for 20 hours; re-fetch the full season once daily, while the prior-day
    # scoreboard above continues to refresh more frequently for settlement.
    season_history_rows = []
    season_cache_path = DATA / "raw" / "ncaa_season_archive.json"
    season_errors = []
    try:
        cached_season_rows = []
        if season_cache_path.exists():
            cached = json.loads(season_cache_path.read_text(encoding="utf-8"))
            cached_at = datetime.fromisoformat(cached.get("fetched_at_utc", "").replace("Z", "+00:00"))
            cache_age_hours = (now - cached_at).total_seconds() / 3600
            if 0 <= cache_age_hours < 20 and isinstance(cached.get("rows"), list):
                cached_season_rows = cached["rows"]
                season_errors = cached.get("errors", []) or []
        if cached_season_rows:
            season_history_rows = cached_season_rows
            cache_detail = f"20-hour cache, age {cache_age_hours:.1f} hours"
        else:
            season_start = date(season - 1, 11, 1)
            season_history_rows, season_errors = fetch_season_results(season_start, slate_date)
            save_json(season_cache_path, {
                "fetched_at_utc": now.isoformat(),
                "start_date": season_start.isoformat(),
                "end_date": slate_date.isoformat(),
                "rows": season_history_rows,
                "errors": season_errors,
            })
            cache_detail = "fresh NCAA.com season-to-date archive"
        archive_status = "OK" if season_history_rows and not season_errors else ("PARTIAL" if season_history_rows else "CHECK")
        status.append({
            "feed": "NCAA current-season completed-game archive",
            "status": archive_status,
            "rows": len(season_history_rows),
            "detail": f"Season-to-date public NCAA scoreboard game log ({cache_detail}); {len(season_errors)} date fetch errors. Comparable results are descriptive research evidence, not retroactive model inputs.",
        })
    except Exception as exc:
        status.append({
            "feed": "NCAA current-season completed-game archive",
            "status": "ERROR",
            "rows": 0,
            "detail": f"Comparable-opponent and historical situational samples may be incomplete: {str(exc)[:180]}",
        })

    combined = merge_schedule_history(prior_history, historical_rows, schedule_rows, season_history_rows)
    # NCAA's historical scoreboard does not reliably include venue or neutral
    # site. Backfill ESPN metadata by Eastern date + unordered team pair; never
    # coerce unknown neutral-site status to a home game in historical replay.
    try:
        espn_history_rows, espn_history_fetch_summary = fetch_historical_espn_schedule(
            combined, DATA / "espn_schedule_history.csv", now=now,
        )
        combined, espn_venue_summary = enrich_schedule_with_espn_venue(
            combined, espn_history_rows
        )
        venue_status = (
            "OK" if espn_venue_summary["neutral_site_unknown"] == 0
            else "PARTIAL" if espn_venue_summary["espn_match_games"] else "UNAVAILABLE"
        )
        status.append({
            "feed": "Historical ESPN venue and neutral-site archive",
            "status": venue_status,
            "rows": espn_venue_summary["espn_match_games"],
            "detail": (
                f"Historical settled games: {espn_venue_summary['games']}; ESPN matchup joins: "
                f"{espn_venue_summary['espn_match_games']}; neutral=true: "
                f"{espn_venue_summary['neutral_site_true']}; neutral=false: "
                f"{espn_venue_summary['neutral_site_false']}; unknown: "
                f"{espn_venue_summary['neutral_site_unknown']}; reversed home/away orientation: "
                f"{espn_venue_summary['reversed_orientation_games']}; midnight date rollovers matched: "
                f"{espn_venue_summary['midnight_rollover_matches']}; dates covered: "
                f"{espn_history_fetch_summary['covered_dates']}/"
                f"{espn_history_fetch_summary['expected_dates']}; fetch errors: "
                f"{espn_history_fetch_summary['fetch_errors']}. Unknown values remain unknown."
            ),
        })
        save_csv(REPORTS / "espn_schedule_history_summary.csv", [{
            **espn_history_fetch_summary, **espn_venue_summary,
        }])
    except Exception as venue_exc:
        status.append({
            "feed": "Historical ESPN venue and neutral-site archive",
            "status": "ERROR",
            "rows": 0,
            "detail": f"Historical venue metadata unavailable; unknown neutral status will be excluded: {str(venue_exc)[:180]}",
        })
    history_df = pd.DataFrame(combined)
    if not history_df.empty and "game_id" in history_df:
        history_df.to_csv(history_path, index=False)
    # Independent NCAA-vs-ESPN schedule reconciliation.
    ncaa_pairs = {frozenset((_norm_team(g.get("home_team","")), _norm_team(g.get("away_team","")))): g for g in ncaa_schedule_rows}
    espn_pairs = {frozenset((_norm_team(g.get("home_team","")), _norm_team(g.get("away_team","")))): g for g in espn_schedule_rows}
    schedule_reconciliation = []
    for pair, game in ncaa_pairs.items():
        other = espn_pairs.get(pair)
        schedule_reconciliation.append({
            "home_team": game.get("home_team"), "away_team": game.get("away_team"),
            "ncaa_game_id": game.get("game_id"), "espn_event_id": other.get("espn_event_id") if other else None,
            "status": "MATCHED" if other else ("ESPN_FEED_UNAVAILABLE" if not espn_schedule_rows else "NOT_FOUND_ON_ESPN"),
        })
    for pair, game in espn_pairs.items():
        if pair not in ncaa_pairs:
            schedule_reconciliation.append({
                "home_team": game.get("home_team"), "away_team": game.get("away_team"),
                "ncaa_game_id": None, "espn_event_id": game.get("espn_event_id"),
                "status": "ESPN_ONLY_NOT_FOUND_ON_NCAA",
            })
    save_csv(REPORTS / "schedule_source_reconciliation.csv", schedule_reconciliation)
    schedule_discrepancies = sum(1 for r in schedule_reconciliation if r["status"] != "MATCHED")
    status.append({
        "feed":"NCAA vs ESPN schedule reconciliation",
        "status":("PARTIAL_SOURCE" if not is_complete_schedule_crosscheck(len(ncaa_schedule_rows), len(espn_schedule_rows)) else ("CHECK" if schedule_discrepancies else "OK")) if espn_schedule_rows else "UNAVAILABLE",
        "rows":len(schedule_reconciliation),
        "detail":f"{len(ncaa_pairs)} NCAA games; {len(espn_pairs)} ESPN games; {schedule_discrepancies} discrepancies. See schedule_source_reconciliation.csv.",
    })

    hoops_key = os.getenv("HOOPSAPI_API_KEY", "")
    target_slate_date = slate_date
    games = []
    odds_cache_path = DATA / "odds.csv"
    odds_observed_at = now.isoformat()
    # Decision-quality quotes go stale after 45 minutes. Reuse the cache only
    # within that same window; older same-day data triggers a live refresh.
    # If the provider is unavailable, the separate 6-hour fallback remains
    # visible as STALE and cannot be used for official-card authorization.
    cached_odds = load_same_day_odds(odds_cache_path, now, max_age_hours=0.75)
    odds_fetched_live = False
    cached_rows_for_slate = filter_cached_odds_to_slate(cached_odds, target_slate_date)
    if cached_odds and cached_rows_for_slate is None:
        status.append({
            "feed": "HoopsAPI odds cache",
            "status": "SLATE_DATE_MISMATCH",
            "rows": 0,
            "detail": f"Fresh cache contains no quotes for requested Eastern slate date {target_slate_date}; it will not suppress a date-correct live fetch.",
        })
        cached_odds = None
    if cached_odds:
        odds_observed_at = cached_odds.get("observed_at")
        odds_rows = cached_rows_for_slate
        cached_frame = pd.DataFrame(odds_rows)
        games = cached_frame[["game_id", "date", "home_team", "away_team"]].drop_duplicates("game_id").to_dict("records") if not cached_frame.empty else []
        movement = []
        status.append({
            "feed":"HoopsAPI odds", "status":"CACHED", "rows":len(odds_rows),
            "detail":f"Using same-day snapshot captured {cached_odds['captured_at']} ({cached_odds['age_hours']:.1f} hours old), filtered to Eastern slate date {target_slate_date}; discarded {cached_odds.get('rejected_quote_count', 0)} stale, invalid-timestamp, or future-dated quote rows; no API request made.",
        })
    else:
        attempt_path = DATA / "hoopsapi_attempt.json"
        recent_attempt, attempt_age_minutes = load_odds_attempt(attempt_path, now=now)
        fetch_error = None
        if recent_attempt:
            attempt_status = str(recent_attempt.get("status", "ERROR")).upper()
            cooldown_minutes = 360 if attempt_status == "RATE_LIMITED" else 60
            fetch_error = (
                f"Skipping live refresh during {cooldown_minutes // 60}h cooldown after "
                f"{attempt_status} {attempt_age_minutes:.0f} minutes ago."
            )
        else:
            try:
                raw_games = fetch_games(hoops_key)
                save_odds_attempt(attempt_path, now=now, status="OK")
                save_json(DATA / "raw" / "hoopsapi_games.json", raw_games)
                all_odds_rows = normalize_odds(raw_games)
                save_csv(odds_cache_path, all_odds_rows)
                save_json(DATA / "odds_meta.json", {"observed_at_utc": now.isoformat()})
                odds_rows = filter_odds_rows_to_date(all_odds_rows, target_slate_date)
                current_frame = pd.DataFrame(odds_rows)
                games = current_frame[["game_id", "date", "home_team", "away_team"]].drop_duplicates("game_id").to_dict("records") if not current_frame.empty else []
                odds_fetched_live = True
                odds_status = "OK" if odds_rows else ("MISSING KEY" if not hoops_key else "EMPTY_FOR_TARGET_DATE" if raw_games else "EMPTY")
                status.append({
                    "feed":"HoopsAPI odds", "status":odds_status, "rows":len(odds_rows),
                    "detail":f"Fetched {len(raw_games)} provider games; retained {len(games)} for Eastern slate date {target_slate_date}. Same-day caching protects the free-tier 10-requests/day limit.",
                })
            except Exception as exc:
                error_text = str(exc)
                attempt_status = "RATE_LIMITED" if "429" in error_text else "ERROR"
                save_odds_attempt(attempt_path, now=now, status=attempt_status, error=error_text)
                fetch_error = f"Live request failed ({error_text[:90]})."
        if fetch_error:
            fallback = load_same_day_odds(odds_cache_path, now, max_age_hours=6)
            fallback_rows_for_slate = filter_cached_odds_to_slate(fallback, target_slate_date)
            if fallback and fallback_rows_for_slate is not None:
                odds_observed_at = fallback.get("observed_at")
                odds_rows = fallback_rows_for_slate
                cached_frame = pd.DataFrame(odds_rows)
                games = cached_frame[["game_id", "date", "home_team", "away_team"]].drop_duplicates("game_id").to_dict("records") if not cached_frame.empty else []
                movement = []
                status_name = "STALE_CACHE_RATE_LIMIT_COOLDOWN" if "RATE_LIMITED" in fetch_error else "STALE_CACHE_AFTER_ERROR"
                status.append({
                    "feed":"HoopsAPI odds", "status":status_name, "rows":len(odds_rows),
                    "detail":f"{fetch_error} Using same-day snapshot captured {fallback['captured_at']} ({fallback['age_hours']:.1f} hours old), filtered to Eastern slate date {target_slate_date}; discarded {fallback.get('rejected_quote_count', 0)} stale, invalid-timestamp, or future-dated quote rows. Recheck prices before use.",
                })
            else:
                odds_rows = []
                status_name = "RATE_LIMITED_COOLDOWN" if "RATE_LIMITED" in fetch_error else "ERROR_COOLDOWN" if "cooldown" in fetch_error.lower() else "ERROR"
                status.append({"feed":"HoopsAPI odds","status":status_name,"rows":0,"detail":(fetch_error + " No usable same-slate cache.")[:220]})

    # Free independent fallback: TheRundown provides delayed pregame NCAAB
    # main lines from DraftKings, FanDuel and BetMGM. Use it only when HoopsAPI
    # has no fresh provider quotes; preserve each price's own update timestamp.
    rundown_key = os.getenv("THERUNDOWN_API_KEY", "")
    primary_quotes_fresh = has_fresh_provider_quotes(odds_rows, now)
    if not primary_quotes_fresh:
        if not rundown_key:
            status.append({
                "feed": "TheRundown free odds",
                "status": "NOT_CONFIGURED",
                "rows": 0,
                "detail": "Optional free-tier fallback key THERUNDOWN_API_KEY is not configured; no request was made.",
            })
        else:
            rundown_cache_path = DATA / "therundown_odds" / "odds.csv"
            rundown_cache = load_same_day_odds(
                rundown_cache_path, now, max_age_hours=0.75
            )
            rundown_cached_rows = (
                filter_cached_odds_to_slate(rundown_cache, target_slate_date)
                if rundown_cache else None
            )
            if rundown_cached_rows:
                rundown_rows = rundown_cached_rows
                rundown_meta = {"status": "CACHED"}
                rundown_detail = (
                    "Reused TheRundown quotes captured "
                    f"{rundown_cache.get('age_hours', 0):.1f} hours ago."
                )
            else:
                rundown_attempt_path = rundown_cache_path.parent / "attempt.json"
                recent_rundown_attempt, rundown_attempt_age = load_odds_attempt(
                    rundown_attempt_path, now=now
                )
                if recent_rundown_attempt:
                    rundown_attempt_status = str(
                        recent_rundown_attempt.get("status", "ERROR")
                    ).upper()
                    rundown_cooldown_minutes = (
                        360 if rundown_attempt_status == "RATE_LIMITED" else 60
                    )
                    rundown_rows = []
                    rundown_meta = {
                        "status": (
                            "RATE_LIMITED_COOLDOWN"
                            if rundown_attempt_status == "RATE_LIMITED"
                            else "ERROR_COOLDOWN"
                        )
                    }
                    rundown_detail = (
                        f"Skipped TheRundown request during "
                        f"{rundown_cooldown_minutes // 60}h cooldown after "
                        f"{rundown_attempt_status} {rundown_attempt_age:.0f} minutes ago."
                    )
                else:
                    try:
                        rundown_rows, rundown_meta = fetch_therundown_odds(
                            rundown_key, target_slate_date,
                            timezone_name="America/New_York",
                        )
                        rundown_rows = filter_odds_rows_to_date(
                            rundown_rows, target_slate_date
                        )
                        rundown_status = str(rundown_meta.get("status", "EMPTY")).upper()
                        save_odds_attempt(
                            rundown_attempt_path,
                            now=now,
                            status=(
                                "RATE_LIMITED" if rundown_status == "RATE_LIMITED"
                                else "ERROR" if rundown_status == "ERROR"
                                else "OK"
                            ),
                            error=rundown_meta.get("detail", ""),
                        )
                        rundown_detail = (
                            f"Fetched {rundown_meta.get('events_returned', 0)} events; "
                            f"{len(rundown_rows)} normalized quote rows."
                        )
                        if rundown_rows:
                            rundown_cache_path.parent.mkdir(parents=True, exist_ok=True)
                            save_csv(rundown_cache_path, rundown_rows)
                            save_json(
                                rundown_cache_path.with_name("odds_meta.json"),
                                {"observed_at_utc": now.isoformat(), **rundown_meta},
                            )
                    except Exception as rundown_exc:
                        rundown_rows = []
                        rundown_meta = {"status": "ERROR"}
                        save_odds_attempt(
                            rundown_attempt_path, now=now, status="ERROR",
                            error=str(rundown_exc)[:160],
                        )
                        rundown_detail = f"Free fallback request failed: {str(rundown_exc)[:120]}"
            if rundown_rows:
                odds_rows = rundown_rows
                odds_fetched_live = rundown_meta.get("status") != "CACHED"
                rundown_frame = pd.DataFrame(odds_rows)
                games = (
                    rundown_frame[["game_id", "date", "home_team", "away_team"]]
                    .drop_duplicates("game_id").to_dict("records")
                )
            status.append({
                "feed": "TheRundown free odds",
                "status": rundown_meta.get("status", "EMPTY"),
                "rows": len(rundown_rows),
                "detail": (
                    rundown_detail
                    + " Free plan: five-minute-delayed pregame main lines from three books; "
                    "provider timestamps are validated per quote."
                )[:280],
            })

    # Secondary live provider: use only when the primary has no usable
    # quotes for this slate. Preserve bookmaker update timestamps and American
    # odds; do not label request time as quote time.
    secondary_key = os.getenv("THE_ODDS_API_KEY", "")
    primary_quotes_fresh = has_fresh_provider_quotes(odds_rows, now)
    if not primary_quotes_fresh and secondary_key:
        try:
            secondary_cache_path = DATA / "secondary_odds" / "odds.csv"
            secondary_cache = load_same_day_odds(
                secondary_cache_path, now, max_age_hours=0.75
            )
            secondary_cached_rows = (
                filter_cached_odds_to_slate(secondary_cache, target_slate_date)
                if secondary_cache else None
            )
            if secondary_cached_rows:
                secondary_rows = secondary_cached_rows
                secondary_status = "CACHED"
                secondary_detail = (
                    "Reused independently captured secondary quotes "
                    f"{secondary_cache.get('age_hours', 0):.1f} hours old."
                )
            else:
                secondary_rows, secondary_meta = fetch_secondary_odds(
                    secondary_key, target_slate_date, timezone_name="America/New_York"
                )
                secondary_rows = filter_odds_rows_to_date(secondary_rows, target_slate_date)
                secondary_status = secondary_meta.get("status", "EMPTY")
                secondary_detail = (
                    f"Fetched {secondary_meta.get('events_returned', 0)} events from "
                    f"secondary provider; {len(secondary_rows)} normalized quote rows."
                )
                if secondary_rows:
                    secondary_cache_path.parent.mkdir(parents=True, exist_ok=True)
                    save_csv(secondary_cache_path, secondary_rows)
                    save_json(
                        secondary_cache_path.with_name("odds_meta.json"),
                        {"observed_at_utc": now.isoformat(), **secondary_meta},
                    )
            if secondary_rows:
                odds_rows = secondary_rows
                odds_fetched_live = secondary_status != "CACHED"
                secondary_frame = pd.DataFrame(odds_rows)
                games = (
                    secondary_frame[["game_id", "date", "home_team", "away_team"]]
                    .drop_duplicates("game_id").to_dict("records")
                )
                status.append({
                    "feed": "The Odds API secondary odds",
                    "status": secondary_status,
                    "rows": len(odds_rows),
                    "detail": (
                        f"Primary provider supplied no usable quotes. {secondary_detail} "
                        "Bookmaker market-update timestamps are retained; freshness is "
                        "validated per quote."
                    ),
                })
            else:
                status.append({
                    "feed": "The Odds API secondary odds",
                    "status": secondary_status,
                    "rows": 0,
                    "detail": "Secondary provider returned no usable quotes for the requested Eastern slate date.",
                })
        except Exception as secondary_exc:
            status.append({
                "feed": "The Odds API secondary odds",
                "status": "ERROR",
                "rows": 0,
                "detail": f"Secondary live odds unavailable: {str(secondary_exc)[:180]}",
            })
    elif not primary_quotes_fresh:
        status.append({
            "feed": "The Odds API secondary odds",
            "status": "NOT_CONFIGURED",
            "rows": 0,
            "detail": (
                "No fresh primary-provider quote was available. Set THE_ODDS_API_KEY "
                "in GitHub Actions secrets to enable independent live fallback pricing. "
                "Any retained primary cache remains stale and cannot authorize a wager."
            ),
        })
    else:
        status.append({
            "feed": "The Odds API secondary odds",
            "status": "SKIPPED_PRIMARY_FRESH",
            "rows": 0,
            "detail": "Primary provider supplied fresh timestamped quotes; secondary requests were skipped to conserve API quota.",
        })

    # HoopsAPI prices are decimal. Older same-day CSV caches predate the
    # explicit odds_format column, so normalize them before EV calculations.
    for odds_row in odds_rows:
        odds_row.setdefault("odds_format", "decimal")
    odds_rows = add_odds_observation_timestamps(odds_rows, odds_observed_at)
    unique_odds_matchups, odds_pairs, duplicate_odds_matchups = build_odds_matchup_summary(odds_rows)
    provider_event_id_count = len({provider_id for ids in odds_pairs.values() for provider_id in ids})
    odds_rows = canonicalize_odds_rows_to_schedule(odds_rows, schedule_rows, odds_pairs)
    if odds_fetched_live:
        movement, _ = append_and_compare(odds_rows, DATA / "odds_history.csv", now.isoformat())
        save_csv(DATA / "market_movement.csv", movement)
    market_quality_rows = build_market_quality(odds_rows, now=now)
    save_csv(REPORTS / "market_quality.csv", market_quality_rows)
    market_quality_status = market_quality_feed_status(market_quality_rows)
    status.append({
        "feed": "Cross-book market quality diagnostics",
        "status": market_quality_status,
        "rows": len(market_quality_rows),
        "detail": (
            "Timestamp-aware per-book quote coverage, median/range, best observed price and raw price dispersion. "
            "STALE means no provider-captured quotes are within the freshness window; engine-observation-only "
            "timestamps do not prove upstream quote freshness. CHECK means some provider-captured quotes are current "
            "but at least one coverage/timestamp/outlier/dispersion warning remains. "
            "Provider capture times are distinguished from engine observation times; stale/unknown quotes are "
            "not treated as current. Observed sample only, not market-wide consensus or sharp-money evidence."
        ),
    })

    playbook_key = os.getenv("PLAYBOOK_API_KEY", "")
    playbook_cache_path = DATA / "raw" / "playbook_splits.json"
    playbook_meta_path = DATA / "raw" / "playbook_splits_meta.json"
    playbook_attempt_path = DATA / "raw" / "playbook_splits_attempt.json"
    all_split_rows = []
    split_rows = []
    split_status = "MISSING KEY"
    split_detail = "Optional free-tier API key not configured"
    if playbook_key:
        cached_splits, cache_state, cache_age = load_splits_cache(
            playbook_cache_path, playbook_meta_path, now=now, max_age_hours=6.0,
            stale_max_age_hours=168.0, expected_slate_date=slate_date.isoformat(),
        )
        cached_all_rows = unwrap_splits(cached_splits or [])
        cached_target_rows = filter_split_rows_to_date(cached_all_rows, slate_date)
        if cache_state == "FRESH":
            all_split_rows = cached_all_rows
            split_rows = cached_target_rows
            split_status = "CACHED" if split_rows else "CACHED_EMPTY"
            split_detail = (
                f"Reused same-slate Playbook aggregate split cache aged {cache_age:.1f}h; "
                f"filtered to {slate_date.isoformat()} Eastern slate date "
                f"({len(all_split_rows)} source rows, {len(split_rows)} retained); "
                "an empty cached response is still reused during its freshness window; no individual wager-size data."
            )
        else:
            recent_attempt, attempt_age = load_splits_attempt(
                playbook_attempt_path, now=now, cooldown_hours=6.0
            )
            if recent_attempt and recent_attempt.get("status") == "ERROR":
                stale_splits, stale_state, stale_age = load_splits_cache(
                    playbook_cache_path, playbook_meta_path, now=now,
                    max_age_hours=0.0, stale_max_age_hours=168.0,
                    expected_slate_date=slate_date.isoformat(),
                )
                stale_all_rows = unwrap_splits(stale_splits or [])
                stale_target_rows = filter_split_rows_to_date(stale_all_rows, slate_date)
                recent_error = sanitize_splits_error(recent_attempt.get("error", "recent request failed"))
                if stale_state == "STALE" and stale_target_rows:
                    all_split_rows = stale_all_rows
                    split_rows = stale_target_rows
                    split_status = "STALE_CACHE_AFTER_ERROR"
                    split_detail = (
                        f"Skipping retry during 6h API cooldown; last request failed {attempt_age:.1f}h ago "
                        f"({recent_error[:100]}). Using same-slate cache aged {stale_age:.1f}h; data is stale."
                    )
                else:
                    split_status = "ERROR_COOLDOWN"
                    split_detail = (
                        f"Skipping retry during 6h API cooldown; last request failed {attempt_age:.1f}h ago "
                        f"({recent_error[:150]}). No usable same-slate cache."
                    )
            else:
                try:
                    splits = fetch_splits(playbook_key)
                    if not isinstance(splits, list) or any(not isinstance(item, dict) for item in splits):
                        raise ValueError("Playbook returned an invalid aggregate-splits payload")
                    all_split_rows = unwrap_splits(splits)
                    split_rows = filter_split_rows_to_date(all_split_rows, slate_date)
                    save_splits_cache(
                        playbook_cache_path, playbook_meta_path, splits,
                        now=now, slate_date=slate_date.isoformat(),
                    )
                    save_splits_attempt(playbook_attempt_path, now=now, status="OK")
                    split_status = "OK" if split_rows else "CHECK"
                    split_detail = (
                        f"Live free-tier aggregate ticket and money percentages; filtered to {slate_date.isoformat()} "
                        f"Eastern slate date ({len(all_split_rows)} source rows, {len(split_rows)} retained); "
                        "no individual wager-size data."
                    )
                except Exception as exc:
                    safe_error = sanitize_splits_error(exc)
                    save_splits_attempt(playbook_attempt_path, now=now, status="ERROR", error=safe_error)
                    stale_splits, stale_state, stale_age = load_splits_cache(
                        playbook_cache_path, playbook_meta_path, now=now,
                        max_age_hours=0.0, stale_max_age_hours=168.0,
                        expected_slate_date=slate_date.isoformat(),
                    )
                    stale_all_rows = unwrap_splits(stale_splits or [])
                    stale_target_rows = filter_split_rows_to_date(stale_all_rows, slate_date)
                    if stale_state == "STALE" and stale_target_rows:
                        all_split_rows = stale_all_rows
                        split_rows = stale_target_rows
                        split_status = "STALE_CACHE_AFTER_ERROR"
                        split_detail = (
                            f"Live request failed ({safe_error[:100]}); using same-slate cache aged {stale_age:.1f}h. "
                            "Data is explicitly stale and aggregate only; retries are paused for 6h."
                        )
                    else:
                        split_status = "ERROR"
                        split_detail = (
                            f"Live request failed ({safe_error[:150]}); no usable same-slate cache. "
                            "Retries are paused for 6h."
                        )
    save_csv(DATA / "market_signals.csv", split_rows)
    status.append({
        "feed": "Playbook aggregate splits",
        "status": split_status,
        "rows": len(split_rows),
        "detail": split_detail,
    })

    # Flag material divergence in either direction; this is aggregate market
    # share data, never evidence of an individual whale ticket.
    divergence = [r for r in split_rows if isinstance(r.get("money_minus_ticket_pct"), (int,float)) and abs(r["money_minus_ticket_pct"]) >= 15]
    save_csv(REPORTS / "split_divergence_watch.csv", divergence)

    coverage_rows = []
    for g in schedule_rows:
        neutral_raw = g.get("neutral_site")
        if isinstance(neutral_raw, bool):
            neutral_site = neutral_raw
        elif str(neutral_raw).strip().lower() in ("true", "1", "yes", "y"):
            neutral_site = True
        elif str(neutral_raw).strip().lower() in ("false", "0", "no", "n"):
            neutral_site = False
        else:
            neutral_site = None
        if neutral_site is None:
            coverage_rows.append({
                "game_id": g.get("game_id"), "date": g.get("date"),
                "tip_time": g.get("tip_time"), "home_team": g.get("home_team"),
                "away_team": g.get("away_team"),
                "projection_status": "VENUE_STATUS_UNKNOWN",
                "home_rating_found": bool(lookup.get(_norm_team(g.get("home_team", "")))) if lookup else False,
                "away_rating_found": bool(lookup.get(_norm_team(g.get("away_team", "")))) if lookup else False,
                "missing_team_names": "",
                "reason": "Neutral-site status is unknown; excluded rather than assuming home-court advantage.",
            })
            continue
        p = project_game(g.get("home_team",""), g.get("away_team",""), lookup, neutral_site=neutral_site) if lookup else None
        if not p:
            missing_names = [
                name for name in (g.get("home_team", ""), g.get("away_team", ""))
                if not lookup.get(_norm_team(name))
            ] if lookup else []
            non_d1_matches = [non_ncaa_d1_classification(name) for name in missing_names]
            all_missing_are_non_d1 = bool(missing_names) and all(non_d1_matches)
            if not lookup:
                projection_status = "RATINGS_UNAVAILABLE"
                reason = "No valid ratings dataset available"
            elif all_missing_are_non_d1:
                projection_status = "NON_NCAA_DI_OPPONENT"
                reason = "Opponent classification verified; no NCAA-DI rating expected, so no rating was fabricated"
            else:
                projection_status = "MISSING_TEAM_RATING"
                reason = "Unresolved team rating; verify alias, classification, and ratings-source coverage"
            coverage_rows.append({
                "game_id": g.get("game_id"), "date": g.get("date"),
                "tip_time": g.get("tip_time"), "home_team": g.get("home_team"),
                "away_team": g.get("away_team"),
                "projection_status": projection_status,
                "home_rating_found": bool(lookup.get(_norm_team(g.get("home_team","")))) if lookup else False,
                "away_rating_found": bool(lookup.get(_norm_team(g.get("away_team","")))) if lookup else False,
                "missing_team_names": "; ".join(missing_names) if lookup else "all teams; ratings unavailable",
                "opponent_classification": "; ".join(
                    f"{name}: {classification['classification']}"
                    for name, classification in zip(missing_names, non_d1_matches)
                    if classification
                ),
                "classification_sources": "; ".join(
                    classification["source"] for classification in non_d1_matches if classification
                ),
                "reason": reason,
            })
            continue
        coverage_rows.append({
            "game_id": g.get("game_id"), "date": g.get("date"),
            "tip_time": g.get("tip_time"), "home_team": g.get("home_team"),
            "away_team": g.get("away_team"), "projection_status": "PROJECTED",
            "home_rating_found": True, "away_rating_found": True,
            "missing_team_names": "",
            "reason": "Both teams matched the ratings lookup",
        })
        v2 = project_game_v2(g.get("home_team",""), g.get("away_team",""), lookup, neutral_site=neutral_site, factor_lookup=factors_lookup)
        if v2:
            p.update(v2)
        v3 = project_game_v3(g.get("home_team",""), g.get("away_team",""), lookup, neutral_site=neutral_site)
        if v3:
            p.update(v3)
        pregame_eligible = is_pregame_game(g, now)
        p.update({"game_id":g.get("game_id"),"date":g.get("date"),"tip_time":g.get("tip_time"),"neutral_site":neutral_site,"pregame_eligible":pregame_eligible})
        projections.append(p)
        if not pregame_eligible:
            coverage_rows[-1]["projection_status"] = "PROJECTION_ONLY_STARTED_GAME"
            coverage_rows[-1]["reason"] = "Game is live/final or scheduled tip has passed; excluded from pregame EV and backtest history"
            continue
        game_odds = align_odds_rows_to_game(g, odds_rows)
        for ev in grade_market_rows(p, game_odds):
            ev["model_version"] = "original_baseline_v1"
            evaluations.append(ev)
        if v2:
            v2_for_markets = {**p, "projected_margin_home": v2["v2_projected_margin_home"], "projected_total": v2["v2_projected_total"], "projected_home": v2["v2_projected_home"], "projected_away": v2["v2_projected_away"]}
            for ev in grade_market_rows(v2_for_markets, game_odds):
                ev["model_version"] = v2["v2_model"]
                evaluations.append(ev)
        if v3:
            v3_for_markets = {**p, "projected_margin_home": v3["v3_projected_margin_home"], "projected_total": v3["v3_projected_total"], "projected_home": v3["v3_projected_home"], "projected_away": v3["v3_projected_away"]}
            for ev in grade_market_rows(v3_for_markets, game_odds):
                ev["model_version"] = v3["v3_model"]
                evaluations.append(ev)

    # Reconcile by Eastern date and normalized unordered team pair. Provider IDs can
    # duplicate one matchup or reverse home/away; preserve all IDs and count matchups once.
    games = unique_odds_matchups
    schedule_pairs = set()
    odds_coverage_rows = []
    for g in schedule_rows:
        pair = (_schedule_date_key(g), tuple(sorted((
            _norm_team(g.get("home_team", "")), _norm_team(g.get("away_team", ""))
        ))))
        schedule_pairs.add(pair)
        odds_ids = odds_pairs.get(pair, [])
        odds_id = odds_ids[0] if odds_ids else None
        odds_coverage_rows.append({
            "schedule_game_id": g.get("game_id"), "home_team": g.get("home_team"),
            "away_team": g.get("away_team"), "odds_game_found": bool(odds_ids),
            "odds_game_id": odds_id, "odds_game_ids": ";".join(odds_ids),
            "provider_event_id_count": len(odds_ids),
            "status": "ODDS_FEED_UNAVAILABLE" if not odds_rows else ("MATCHED" if odds_ids else "NO_ODDS_GAME_MATCH"),
        })
    odds_only_rows = [
        {
            "date": matchup["date"], "home_team": matchup["home_team"],
            "away_team": matchup["away_team"],
            "provider_game_ids": matchup["provider_game_ids"],
            "provider_event_id_count": matchup["provider_event_id_count"],
            "status": "ODDS_GAME_NOT_ON_NCAA_DAILY_SCHEDULE",
        }
        for matchup in games
        if (
            matchup["date"],
            tuple(sorted((
                _norm_team(matchup["home_team"]), _norm_team(matchup["away_team"])
            ))),
        ) not in schedule_pairs
    ]
    save_csv(REPORTS / "schedule_odds_reconciliation.csv", odds_coverage_rows)
    save_csv(REPORTS / "odds_only_games.csv", odds_only_rows)
    save_csv(REPORTS / "duplicate_odds_matchups.csv", duplicate_odds_matchups)
    for feed_status in status:
        if feed_status.get("feed") == "HoopsAPI odds" and odds_rows:
            feed_status["detail"] += (
                f" Pair/date deduplication: {len(games)} unique matchups from "
                f"{provider_event_id_count} provider event IDs; "
                f"{len(duplicate_odds_matchups)} duplicate matchup pairs."
            )
    unmatched_schedule = sum(1 for r in odds_coverage_rows if not r["odds_game_found"])
    status.append({
        "feed": "NCAA schedule vs odds reconciliation",
        "status": "ODDS_FEED_UNAVAILABLE" if not odds_rows else ("OK" if unmatched_schedule == 0 and not odds_only_rows else "CHECK"),
        "rows": len(odds_coverage_rows),
        "detail": ("No odds rows available because the odds feed failed or was unavailable; no game-level market coverage conclusions can be drawn."
                   if not odds_rows else f"{len(odds_coverage_rows)-unmatched_schedule} schedule games matched to odds; {unmatched_schedule} without odds; {len(odds_only_rows)} odds-only games. See reconciliation CSVs."),
    })
    save_csv(REPORTS / "projections.csv", projections)
    model_comparison = build_model_comparison(projections, now.isoformat())
    save_csv(REPORTS / "model_comparison.csv", model_comparison.to_dict("records"))
    save_csv(REPORTS / "coverage_reconciliation.csv", coverage_rows)
    missing_count = sum(1 for r in coverage_rows if r["projection_status"] in ("MISSING_TEAM_RATING", "RATINGS_UNAVAILABLE"))
    non_d1_count = sum(1 for r in coverage_rows if r["projection_status"] == "NON_NCAA_DI_OPPONENT")
    started_count = sum(1 for r in coverage_rows if r["projection_status"] == "PROJECTION_ONLY_STARTED_GAME")
    pregame_count = sum(1 for r in coverage_rows if r["projection_status"] == "PROJECTED")
    ratings_match_count = sum(1 for r in coverage_rows if r.get("home_rating_found") and r.get("away_rating_found"))
    missing_details = "; ".join(
        f"{r.get('home_team')} vs {r.get('away_team')} ({r.get('missing_team_names')})"
        for r in coverage_rows if r["projection_status"] in ("MISSING_TEAM_RATING", "RATINGS_UNAVAILABLE")
    )
    non_d1_details = "; ".join(
        f"{r.get('home_team')} vs {r.get('away_team')} [{r.get('opponent_classification')}]"
        for r in coverage_rows if r["projection_status"] == "NON_NCAA_DI_OPPONENT"
    )
    status.append({
        "feed": "Projection coverage reconciliation",
        "status": "OK" if missing_count == 0 else "CHECK",
        "rows": len(coverage_rows),
        "detail": f"{ratings_match_count} games have both team ratings; {pregame_count} are pregame-eligible; {started_count} already started and are excluded from EV/backtesting; {non_d1_count} games involve verified non-NCAA-DI opponents and are intentionally not projected; {missing_count} unresolved rating matches. Unresolved: {missing_details or 'none'}. Non-DI: {non_d1_details or 'none'}. See coverage_reconciliation.csv.",
    })
    save_csv(REPORTS / "evaluations.csv", evaluations)
    model_market_history = append_model_market_history(
        DATA / "model_market_history.csv", evaluations
    )
    status.append({
        "feed": "Persistent V1/V2 market-pick history",
        "status": "OK" if not model_market_history.empty else "NO_MARKET_ROWS",
        "rows": len(model_market_history),
        "detail": "Append-only pregame market evaluations by model, game, book, market, side, line, price and capture time; duplicate snapshots are ignored.",
    })
    availability_rows = []
    try:
        espn_availability_rows, injury_payload = fetch_injuries()
        save_json(DATA / "raw" / "espn_injuries.json", injury_payload)
        availability_rows.extend(espn_availability_rows)
        injury_status = "OK_WITH_ENTRIES" if espn_availability_rows else "OK_EMPTY"
        injury_detail = (f"{len(espn_availability_rows)} reported injury entries; ESPN MBB coverage is sparse and empty does not mean all players are available."
                         if espn_availability_rows else "ESPN returned no listed injuries; MBB coverage is sparse, so this does not confirm player availability.")
        status.append({"feed":"ESPN MBB injuries","status":injury_status,"rows":len(espn_availability_rows),"detail":injury_detail})
    except Exception as exc:
        status.append({"feed":"ESPN MBB injuries","status":"ERROR","rows":0,"detail":f"Availability unknown; ESPN feed failed: {str(exc)[:180]}"})

    # Tip-Off Status aggregates selected conference reports and secondary notes.
    # Keep provenance explicit and never turn RSS alerts into automatic model adjustments.
    try:
        availability_change_rows, availability_meta = fetch_availability_changes()
        save_json(DATA / "raw" / "tipoff_status_changes.json", {
            **availability_meta, "items": availability_change_rows,
        })
        availability_rows.extend(availability_change_rows)
        change_status = "OK_WITH_ENTRIES" if availability_change_rows else "OK_EMPTY"
        status.append({
            "feed":"Tip-Off Status availability-change monitor",
            "status":change_status,
            "rows":len(availability_change_rows),
            "detail":"Free public RSS; selected conference coverage only. Unofficial notes are labeled separately, source text and links are retained, and no automatic player adjustment is applied.",
        })
    except Exception as exc:
        status.append({
            "feed":"Tip-Off Status availability-change monitor",
            "status":"ERROR","rows":0,
            "detail":f"Secondary availability monitor unavailable; ESPN and official team checks remain separate: {str(exc)[:180]}",
        })
    save_csv(DATA / "availability.csv", availability_rows)
    research_schedule_rows = enrich_schedule_context(schedule_rows, espn_schedule_rows)
    try:
        travel_lookup, travel_meta = fetch_travel_context(research_schedule_rows)
        travel_status = (
            "OK_VERIFIED_GEO_POINT_PROXY"
            if travel_meta.get("games_with_both_team_origins", 0) > 0
            else "PARTIAL_NO_COMPLETE_TEAM_ORIGINS"
        )
        status.append({
            "feed": "Travel and venue geography",
            "status": travel_status,
            "rows": travel_meta.get("games_with_both_team_origins", 0),
            "detail": (
                f"{travel_meta.get('games_with_both_team_origins', 0)} games with both team origins; "
                f"{travel_meta.get('games_with_destination_geocode', 0)} destination geocodes; "
                f"{travel_meta.get('team_home_venues_matched', 0)} home venue locations mapped from "
                f"{travel_meta.get('team_home_venue_ids_known', 0)} registered team venue IDs; "
                f"{travel_meta.get('curated_place_points', 0)} curated place points and "
                f"{travel_meta.get('exact_venue_overrides', 0)} exact venue pins and "
                f"{travel_meta.get('manual_team_home_overrides', 0)} manual team-home overrides loaded; "
                f"county-subdivision fallback {travel_meta.get('county_subdivisions_status', 'UNKNOWN')} "
                f"({travel_meta.get('county_subdivisions_places', 0)} names). "
                "Great-circle distances between verified venue pins or Census internal points; "
                "local tip/timezone shown when available; actual road/flight duration unavailable; "
                "no projection adjustment."
            ),
        })
    except Exception as exc:
        travel_lookup = {}
        status.append({
            "feed": "Travel and venue geography",
            "status": "ERROR_UNKNOWN_NO_ADJUSTMENT",
            "rows": 0,
            "detail": f"Travel evidence unavailable; no distance/timezone adjustment applied: {str(exc)[:180]}",
        })
    investigative_rows = build_investigative_research(
        research_schedule_rows, history_df.to_dict("records") if not history_df.empty else [],
        availability_rows, lookup, factors_lookup, player_lookup, travel_lookup,
    )
    save_csv(REPORTS / "investigative_research.csv", investigative_rows)
    local_tip_rows = sum(
        bool(row.get("home_team_local_tip_time") and row.get("away_team_local_tip_time"))
        for row in investigative_rows
    )
    local_tip_home_samples = sum(int(row.get("home_team_local_tip_history_sample") or 0) for row in investigative_rows)
    local_tip_away_samples = sum(int(row.get("away_team_local_tip_history_sample") or 0) for row in investigative_rows)
    status.append({
        "feed": "Team-local tip-time history",
        "status": "DESCRIPTIVE_ONLY" if local_tip_rows else "HOME_TIMEZONE_CONTEXT_UNAVAILABLE",
        "rows": local_tip_rows,
        "detail": (
            "Current Eastern scoreboard tip converted to each team's registered home timezone; "
            "historical completed games converted to the same team-local clock with a strict pre-tip cutoff. "
            f"Matched historical samples: home={local_tip_home_samples}, away={local_tip_away_samples}. "
            "Per-game W-L and average margin are descriptive; samples under 5 are LOW_SAMPLE. "
            "No projection or betting adjustment."
        ),
    })
    # Optional alternate-line discovery. The provider requires one event-scoped request
    # per game and charges quota for additional markets, so this is explicit opt-in.
    alternate_rows = []
    alternate_meta = {"status": "DISABLED", "source": "The Odds API alternates",
                      "detail": "Set THE_ODDS_API_ALTERNATES_ENABLED=1 to enable bounded alternate-line retrieval."}
    if os.getenv("THE_ODDS_API_ALTERNATES_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
        alternate_key = os.getenv("THE_ODDS_API_KEY", "")
        if alternate_key:
            ranked = rank_alternate_candidates(
                evaluations, projections, investigative_rows, max_candidates=20
            )
            try:
                max_alt_events = max(1, min(20, int(os.getenv("THE_ODDS_API_ALTERNATES_MAX_EVENTS", "20"))))
            except ValueError:
                max_alt_events = 8
            shortlist = ranked[:max_alt_events]
            alternate_cache_path = DATA / "alternate_odds.csv"
            cached_alternates = load_same_day_odds(alternate_cache_path, now, max_age_hours=0.75)
            cached_alt_rows = (
                filter_odds_rows_to_date(cached_alternates.get("rows", []), slate_date)
                if cached_alternates else []
            )
            cached_pairs = {
                frozenset((_norm_team(row.get("home_team", "")), _norm_team(row.get("away_team", ""))))
                for row in cached_alt_rows
            }
            missing_alt_shortlist = [
                item for item in shortlist
                if frozenset((_norm_team(item.get("home_team", "")),
                              _norm_team(item.get("away_team", "")))) not in cached_pairs
            ]
            new_alternate_rows, alternate_meta = fetch_alternate_odds(
                alternate_key, slate_date, missing_alt_shortlist, max_events=max_alt_events
            ) if missing_alt_shortlist else ([], {
                "status": "CACHED", "source": "The Odds API alternates",
                "candidate_matchups": len(shortlist), "events_requested": 0,
                "quote_rows": len(cached_alt_rows),
            })
            alternate_rows = cached_alt_rows + new_alternate_rows
            if new_alternate_rows:
                cache_frame = pd.DataFrame(alternate_rows)
                cache_frame["_capture_sort"] = pd.to_datetime(
                    cache_frame.get("captured_at"), utc=True, errors="coerce"
                )
                cache_keys = ["game_id", "book", "period", "market", "side", "line"]
                cache_frame = cache_frame.sort_values("_capture_sort").drop_duplicates(
                    [key for key in cache_keys if key in cache_frame.columns], keep="last"
                ).drop(columns=["_capture_sort"])
                cache_frame.to_csv(alternate_cache_path, index=False)
                alternate_rows = cache_frame.to_dict("records")
            alternate_meta["cached_quote_rows"] = len(cached_alt_rows)
            alternate_meta["new_quote_rows"] = len(new_alternate_rows)
            if alternate_rows:
                alt_rows = add_odds_observation_timestamps(alternate_rows, now.isoformat())
                _, alt_pair_ids, _ = build_odds_matchup_summary(alt_rows)
                alt_rows = canonicalize_odds_rows_to_schedule(alt_rows, schedule_rows, alt_pair_ids)
                odds_rows.extend(alt_rows)
                # Rebuild quality after alternates are appended so each exact alternate
                # book/market/side/line can be corroborated in the decision ledger.
                market_quality_rows = build_market_quality(odds_rows, now=now)
                save_csv(REPORTS / "market_quality.csv", market_quality_rows)
                market_quality_status = market_quality_feed_status(market_quality_rows)
                for feed in status:
                    if feed.get("feed") == "Cross-book market quality diagnostics":
                        feed["status"] = market_quality_status
                        feed["rows"] = len(market_quality_rows)
                        feed["detail"] += " Alternate-line quotes included in the refreshed quality snapshot."
                if new_alternate_rows:
                    alt_movement, _ = append_and_compare(
                        new_alternate_rows, DATA / "odds_history.csv", now.isoformat()
                    )
                    if alt_movement:
                        movement.extend(alt_movement)
                        save_csv(DATA / "market_movement.csv", movement)
                for projection in projections:
                    if not projection.get("pregame_eligible"):
                        continue
                    projection_pair = frozenset((_norm_team(projection.get("home_team", "")),
                                                 _norm_team(projection.get("away_team", ""))))
                    game = next((g for g in schedule_rows if frozenset((
                        _norm_team(g.get("home_team", "")), _norm_team(g.get("away_team", "")))) == projection_pair), None)
                    if game is None:
                        continue
                    game_alt_odds = align_odds_rows_to_game(game, alt_rows)
                    if not game_alt_odds:
                        continue
                    for ev in grade_market_rows(projection, game_alt_odds):
                        ev["model_version"] = "original_baseline_v1"
                        evaluations.append(ev)
                    if projection.get("v2_projected_margin_home") is not None:
                        v2_projection = {**projection,
                            "projected_margin_home": projection["v2_projected_margin_home"],
                            "projected_total": projection.get("v2_projected_total"),
                            "projected_home": projection.get("v2_projected_home"),
                            "projected_away": projection.get("v2_projected_away")}
                        for ev in grade_market_rows(v2_projection, game_alt_odds):
                            ev["model_version"] = projection.get("v2_model", "experimental_v2")
                            evaluations.append(ev)
                    if projection.get("v3_projected_margin_home") is not None:
                        v3_projection = {**projection,
                            "projected_margin_home": projection["v3_projected_margin_home"],
                            "projected_total": projection.get("v3_projected_total"),
                            "projected_home": projection.get("v3_projected_home"),
                            "projected_away": projection.get("v3_projected_away")}
                        for ev in grade_market_rows(v3_projection, game_alt_odds):
                            ev["model_version"] = projection.get("v3_model", "experimental_v3_hca_neutral_total")
                            evaluations.append(ev)
        else:
            alternate_meta = {"status": "MISSING_KEY", "source": "The Odds API alternates",
                              "detail": "Alternates enabled but THE_ODDS_API_KEY is not configured."}
    status.append({
        "feed": "The Odds API alternate spreads/totals",
        "status": alternate_meta.get("status", "UNKNOWN"),
        "rows": len(alternate_rows), "detail": str(alternate_meta),
    })


    decision_ledger = build_decision_ledger(
        evaluations, investigative_rows, projections, now.isoformat(), market_quality_rows
    )
    save_csv(REPORTS / "decision_ledger.csv", decision_ledger)
    status.append({
        "feed": "Integrated decision engine",
        "status": "RESEARCH_ONLY_GATED",
        "rows": len(decision_ledger),
        "detail": "Ranks market research workload and surfaces disagreement/evidence blockers. Model-only signals do not authorize wagers or veto independent human handicaps; exact price and material availability still require verification. V1/V2 projections are unchanged.",
    })
    pregame_projections = [p for p in projections if p.get("pregame_eligible") is True]
    for projection in pregame_projections:
        projection.setdefault("projected_at_utc", now.isoformat())
    projection_history = DATA / "projection_history.csv"
    update_projection_history(projection_history, pregame_projections)
    backtest_rows, backtest_summary = evaluate_backtest(DATA / "schedule_history.csv", projection_history)
    # Use every settled schedule result in the archived quote date window,
    # including games with no V1 projection, so missing-market coverage is not
    # understated by the model backtest's smaller projection-matched cohort.
    settled_schedule_results = pd.read_csv(DATA / "schedule_history.csv")
    market_result_match_audit = build_market_result_match_audit(
        DATA / "odds_history.csv", settled_schedule_results
    )
    save_csv(
        REPORTS / "market_result_match_audit.csv",
        market_result_match_audit.to_dict("records"),
    )
    status.append({
        "feed": "Pregame market quote to settled-result matching audit",
        "status": (
            "NO_ELIGIBLE_QUOTE_ROWS" if market_result_match_audit.empty
            else "MATCH_REVIEW_REQUIRED"
            if market_result_match_audit["status"].eq("MATCH_REVIEW_REQUIRED").any()
            else "AUDIT_AVAILABLE"
        ),
        "rows": len(market_result_match_audit),
        "detail": (
            "Counts stable game-ID matches, unique date/team fallback matches, ambiguous fallback events, "
            "unmatched quote games, and all settled schedule games without any pre-tip quote by period/market, "
            "including games without a V1 projection. "
            "Historical archive snapshot time and live observation time are used when available; "
            "this is archive coverage, not the 60-minute bet-selection eligibility test."
        ),
    })
    bet_selection_summary, bet_selection_detail = build_bet_selection_backtest(
        DATA / "model_market_history.csv", backtest_rows
    )
    freshness_sensitivity_frames = []
    if not bet_selection_summary.empty:
        primary_freshness = bet_selection_summary.copy()
        primary_freshness["freshness_window_role"] = "PRIMARY_60_MINUTES"
        freshness_sensitivity_frames.append(primary_freshness)
    for freshness_window in (120, 180):
        sensitivity_summary, _ = build_bet_selection_backtest(
            DATA / "model_market_history.csv",
            backtest_rows,
            max_quote_age_minutes=freshness_window,
            bootstrap_iterations=0,
        )
        if not sensitivity_summary.empty:
            sensitivity_summary = sensitivity_summary.copy()
            sensitivity_summary["freshness_window_role"] = "SENSITIVITY_ONLY"
            sensitivity_summary["date_block_ci_status"] = "NOT_COMPUTED_FOR_SENSITIVITY"
            sensitivity_summary["uncertainty_method"] = (
                "WILSON_BINOMIAL_REFERENCE_ONLY; DATE_BLOCK_BOOTSTRAP_SKIPPED_FOR_SENSITIVITY"
            )
            freshness_sensitivity_frames.append(sensitivity_summary)
    bet_selection_freshness_sensitivity = (
        pd.concat(freshness_sensitivity_frames, ignore_index=True, sort=False)
        if freshness_sensitivity_frames else pd.DataFrame()
    )
    save_csv(
        REPORTS / "bet_selection_freshness_sensitivity.csv",
        bet_selection_freshness_sensitivity.to_dict("records"),
    )
    save_csv(REPORTS / "bet_selection_backtest.csv", bet_selection_summary.to_dict("records"))
    save_csv(REPORTS / "bet_selection_backtest_detail.csv", bet_selection_detail.to_dict("records"))
    bet_selection_slices = build_bet_selection_market_price_slices(bet_selection_detail)
    save_csv(REPORTS / "bet_selection_market_price_slices.csv", bet_selection_slices.to_dict("records"))
    walk_forward_selection_summary, walk_forward_selection_detail = build_chronological_selection_validation(
        bet_selection_detail
    )
    save_csv(
        REPORTS / "chronological_bet_selection_validation.csv",
        walk_forward_selection_summary.to_dict("records"),
    )
    save_csv(
        REPORTS / "chronological_bet_selection_validation_detail.csv",
        walk_forward_selection_detail.to_dict("records"),
    )
    selection_status = (
        "NO_SETTLED_MARKET_CANDIDATES" if bet_selection_summary.empty
        else "INSUFFICIENT_HISTORICAL_SAMPLE"
        if bet_selection_summary["status"].eq("INSUFFICIENT_SAMPLE").all()
        else "EVALUATION_ONLY"
    )
    status.append({
        "feed": "Bet-selection quote-freshness sensitivity",
        "status": "DESCRIPTIVE_ONLY" if not bet_selection_freshness_sensitivity.empty else "NO_ELIGIBLE_SELECTIONS",
        "rows": len(bet_selection_freshness_sensitivity),
        "detail": (
            "Compares the strict 60-minute primary selection pool with 120- and 180-minute diagnostic windows. "
            "Wider windows are sensitivity checks only; they do not replace the primary freshness rule or "
            "authorize stale quotes as executable prices."
        ),
    })
    status.append({
        "feed": "Market-specific bet selection backtest",
        "status": selection_status,
        "rows": len(bet_selection_detail),
        "detail": (
            "Top-5/10/20 and probability-threshold rules are evaluated independently in the all-market pool, "
            "each full-game market, and each market/decimal-price band. One best-priced selection per game "
            "within each pool; latest pre-tip quote per book within 60 minutes, most widely quoted exact line, "
            "best available decimal price. Moneylines below 1.10 decimal remain excluded from straight-bet pools. "
            "Minimum interpretation threshold: 100 bets across 10 dates. Diagnostic only; not a calibrated betting edge."
        ),
    })
    walk_forward_status = (
        "NO_ELIGIBLE_SELECTIONS" if walk_forward_selection_summary.empty
        else "WALK_FORWARD_EVALUATION_ONLY"
        if walk_forward_selection_summary["status"].eq("WALK_FORWARD_EVALUATION_ONLY").any()
        else "INSUFFICIENT_HISTORICAL_SAMPLE"
    )
    status.append({
        "feed": "Chronological walk-forward selection validation",
        "status": walk_forward_status,
        "rows": len(walk_forward_selection_detail),
        "detail": (
            "For each held-out slate date, the selection rule is chosen using only earlier dates, then applied "
            "to that date. Reports training/holdout bets, win rate, ROI, Wilson intervals and date-block uncertainty. "
            "Small holdout cohorts remain explicitly insufficient; no threshold is promoted from in-sample performance."
        ),
    })
    status.append({
        "feed": "Bet-selection market and price-band diagnostics",
        "status": "DESCRIPTIVE_ONLY" if not bet_selection_slices.empty else "NO_ELIGIBLE_SELECTIONS",
        "rows": len(bet_selection_slices),
        "detail": "Shows both the selection pool (all markets, one market, or one market/price band) and the actual selected market, side, and decimal-price band. Win-rate intervals exclude pushes; flat-stake ROI includes pushes in the stake denominator. Small slices are descriptive, not proof of an edge.",
    })
    hybrid_margin_total_backtest = build_hybrid_margin_total_backtest(backtest_rows)
    save_csv(
        REPORTS / "hybrid_margin_total_backtest.csv",
        hybrid_margin_total_backtest.to_dict("records"),
    )
    hybrid_status = (
        "NO_PAIRED_V2_COMPONENTS" if hybrid_margin_total_backtest.empty
        else "INSUFFICIENT_SAMPLE"
        if hybrid_margin_total_backtest["status"].eq("INSUFFICIENT_SAMPLE").all()
        else "EVALUATION_ONLY"
    )
    status.append({
        "feed": "Paired V1/V2 margin-total component and hybrid experiment",
        "status": hybrid_status,
        "rows": int(len(hybrid_margin_total_backtest)),
        "detail": (
            "V1, each immutable V2 version, V2-margin/V1-total and V1-margin/V2-total are "
            "scored on each exact paired settled-game cohort. Reports MAE/RMSE/bias, winner "
            "direction, paired game-bootstrap and tip-date-block intervals. Diagnostic only; "
            "no fitted weights, model promotion, probability or ROI claim."
        ),
    })
    v3_hca_neutral_summary = evaluate_v3_hca_neutral_experiment(backtest_rows)
    save_csv(REPORTS / "v3_hca_neutral_backtest_summary.csv", [v3_hca_neutral_summary])
    status.append({
        "feed": "Experimental V3 HCA-neutral total evaluation",
        "status": v3_hca_neutral_summary.get("status", "NO_DATA"),
        "rows": v3_hca_neutral_summary.get("games", 0),
        "detail": (
            f"Paired pregame games: {v3_hca_neutral_summary.get('games', 0)}; "
            f"V1 total MAE: {v3_hca_neutral_summary.get('v1_total_mae')}; "
            f"V3 total MAE: {v3_hca_neutral_summary.get('v3_total_mae')}; "
            f"V3-minus-V1 total MAE: {v3_hca_neutral_summary.get('v3_minus_v1_total_mae')} "
            f"(95% CI {v3_hca_neutral_summary.get('delta_ci95_low')} to {v3_hca_neutral_summary.get('delta_ci95_high')}). "
            "V3 margin is unchanged from V1; V3 is diagnostic only, no parameter fitting or ROI claim."
        ),
    })
    backtest_diagnostics = build_backtest_diagnostics(backtest_rows)
    selective_winner_diagnostics = build_selective_winner_accuracy_diagnostics(backtest_rows)
    chronological_winner_confidence = build_chronological_winner_confidence_bands(backtest_rows)
    save_csv(REPORTS / "chronological_winner_confidence_bands.csv", chronological_winner_confidence.to_dict("records"))
    market_history_coverage = build_market_history_coverage(DATA / "odds_history.csv", DATA / "schedule_history.csv")
    save_csv(REPORTS / "market_history_coverage.csv", market_history_coverage.to_dict("records"))
    market_snapshot_depth = build_pregame_market_snapshot_depth(DATA / "odds_history.csv")
    save_csv(REPORTS / "market_snapshot_depth.csv", market_snapshot_depth.to_dict("records"))
    status.append({
        "feed": "Per-game pregame market snapshot depth",
        "status": "NO_SNAPSHOT_DEPTH_ROWS" if market_snapshot_depth.empty else "AUDIT_AVAILABLE",
        "rows": int(len(market_snapshot_depth)),
        "detail": (
            "One row per provider game/period/market. Counts strict pre-tip quote rows, distinct capture timestamps, "
            "books, sides, timestamp provenance, paired same-book moneyline coverage, and home/away capture skew."
        ),
    })
    missing_full_game_moneyline = build_missing_market_schedule_events(
        DATA / "odds_history.csv",
        DATA / "schedule_history.csv",
        period="ft",
        market="moneyline",
    )
    missing_full_game_moneyline = classify_missing_market_schedule_events(
        missing_full_game_moneyline
    )
    save_csv(
        REPORTS / "missing_full_game_moneyline_schedule_events.csv",
        missing_full_game_moneyline.to_dict("records"),
    )
    known_non_d1_missing = int(
        missing_full_game_moneyline["division_classification_status"]
        .eq("VERIFIED_NON_NCAA_D1_OPPONENT").sum()
    )
    unresolved_missing = int(
        missing_full_game_moneyline["division_classification_status"].eq("UNRESOLVED").sum()
    )
    status.append({
        "feed": "Missing full-game moneyline schedule-event classification",
        "status": (
            "NO_MISSING_SCHEDULE_EVENTS" if missing_full_game_moneyline.empty
            else "FULLY_CLASSIFIED" if unresolved_missing == 0
            else "PARTIALLY_CLASSIFIED"
        ),
        "rows": int(len(missing_full_game_moneyline)),
        "detail": (
            f"{known_non_d1_missing} events have a verified non-NCAA-DI opponent; "
            f"{unresolved_missing} remain unresolved. Unresolved events are not presumed to be D-I "
            "market-feed failures. See missing_full_game_moneyline_schedule_events.csv for event-level evidence."
        ),
    })
    market_favorite_results, market_favorite_summary = evaluate_market_favorite_accuracy(
        DATA / "odds_history.csv", backtest_rows
    )
    paired_market_winner_comparison = build_paired_market_winner_comparison(
        backtest_rows, market_favorite_results
    )
    identical_game_v1_v2_market = build_identical_game_v1_v2_market_comparison(
        backtest_rows, market_favorite_results, minimum_sample=100
    )
    save_csv(REPORTS / "identical_game_v1_v2_market_comparison.csv",
             identical_game_v1_v2_market.to_dict("records"))
    identical_game_cohort = (
        identical_game_v1_v2_market.iloc[0]
        if not identical_game_v1_v2_market.empty else None
    )
    identical_game_detail = (
        (
            f"Exact overlap: {int(identical_game_cohort['paired_games'])} games; "
            f"eligible V1/V2 games: {int(identical_game_cohort['eligible_v1_v2_games'])}; "
            f"market-favorite games: {int(identical_game_cohort['market_favorite_games'])}; "
            f"model-to-market match: {identical_game_cohort['model_to_market_match_pct']}%; "
            f"market-to-model match: {identical_game_cohort['market_to_model_match_pct']}%; "
            f"date-block CI: {identical_game_cohort['date_block_ci_status']} across "
            f"{int(identical_game_cohort['evaluation_dates'])} evaluation dates; "
            f"model games without market: {int(identical_game_cohort['model_games_without_market'])}; "
            f"market games without model: {int(identical_game_cohort['market_games_without_models'])}. "
        )
        if identical_game_cohort is not None
        else "No eligible V1/V2 or market-favorite rows are available. "
    ) + (
        "V1, primary four-factor V2, and market favorite are compared on the exact same settled games, "
        "with paired bootstrap confidence intervals and exact McNemar tests. Accuracy diagnostic only."
    )
    status.append({
        "feed": "Identical-game V1 versus V2 versus market winner comparison",
        "status": (
            identical_game_cohort["status"]
            if identical_game_cohort is not None else "NO_IDENTICAL_GAMES"
        ),
        "rows": (
            int(identical_game_cohort["paired_games"])
            if identical_game_cohort is not None else 0
        ),
        "detail": identical_game_detail,
    })
    backtest_outliers = build_backtest_outliers(backtest_rows, limit_per_group=5)
    probability_results, probability_summary = evaluate_market_probability_history(
        DATA / "model_market_history.csv", backtest_rows, market_variant="main"
    )
    moneyline_market_calibration = build_moneyline_market_calibration_comparison(
        probability_results, market_favorite_results, minimum_sample=100
    )
    save_csv(REPORTS / "moneyline_market_calibration_comparison.csv",
             moneyline_market_calibration.to_dict("records"))
    moneyline_calibration_status = (
        "NO_PAIRED_MONEYLINE_GAMES" if moneyline_market_calibration.empty
        else "PAIRED_EVALUATION_ONLY"
        if moneyline_market_calibration["status"].eq("PAIRED_EVALUATION_ONLY").any()
        else "INSUFFICIENT_SAMPLE"
    )
    status.append({
        "feed": "Paired moneyline calibration versus no-vig market",
        "status": moneyline_calibration_status,
        "rows": int(moneyline_market_calibration["paired_games"].sum())
        if not moneyline_market_calibration.empty else 0,
        "detail": (
            "Model home-win probabilities are compared with median no-vig probabilities "
            "from paired same-book home/away quotes on identical settled game IDs and outcomes. "
            "Brier/log-loss deltas and paired bootstrap intervals are reported; this is "
            "not betting ROI or authorization to apply a calibration map."
        ),
    })
    alternate_probability_results, alternate_probability_summary = evaluate_market_probability_history(
        DATA / "model_market_history.csv", backtest_rows, market_variant="alternate"
    )
    probability_summary["market_variant"] = "main"
    alternate_probability_summary["market_variant"] = "alternate"
    market_probability_summary = pd.concat(
        [probability_summary, alternate_probability_summary], ignore_index=True
    )
    save_csv(REPORTS / "alternate_market_probability_results.csv",
             alternate_probability_results.to_dict("records"))
    save_csv(REPORTS / "alternate_market_probability_summary.csv",
             alternate_probability_summary.to_dict("records"))
    alternate_paired_market_comparison = build_paired_market_probability_comparison(
        alternate_probability_results, period="full_game_alternate"
    )
    save_csv(REPORTS / "alternate_paired_market_comparison.csv",
             alternate_paired_market_comparison.to_dict("records"))
    first_half_probability_results, first_half_probability_summary = (
        evaluate_first_half_market_probability_history(
            DATA / "model_market_history.csv", DATA / "first_half_history_v2.csv"
        )
    )
    paired_market_comparison = pd.concat([
        build_paired_market_probability_comparison(
            probability_results, period="full_game"
        ),
        build_paired_market_probability_comparison(
            first_half_probability_results, period="h1"
        ),
    ], ignore_index=True)
    full_calibration_bins, full_calibration_summary = build_calibration_diagnostics(
        probability_results, period="full_game"
    )
    h1_calibration_bins, h1_calibration_summary = build_calibration_diagnostics(
        first_half_probability_results, period="h1"
    )
    calibration_bins = pd.concat(
        [full_calibration_bins, h1_calibration_bins], ignore_index=True
    )
    calibration_summary = pd.concat(
        [full_calibration_summary, h1_calibration_summary], ignore_index=True
    )
    REPORTS.mkdir(parents=True, exist_ok=True)
    # Pull the independently maintained daily Torvik time-machine archive.
    # It is date-keyed as a morning snapshot, so the replay uses only D-1 for
    # games on D and never invents an observation timestamp.
    torvik_daily_archive_path = DATA / "torvik_daily_archive.csv"
    torvik_archive_fetch_status = "ERROR"
    torvik_archive_fetch_detail = ""
    try:
        incoming_archive = fetch_daily_archive(season)
        saved_archive = update_daily_archive(torvik_daily_archive_path, incoming_archive)
        torvik_archive_fetch_status = "OK"
        torvik_archive_fetch_detail = (
            f"Validated {len(saved_archive)} season/date/team rows across "
            f"{saved_archive['date'].nunique()} snapshot dates."
        )
    except Exception as archive_exc:
        if torvik_daily_archive_path.exists():
            try:
                saved_archive = pd.read_csv(torvik_daily_archive_path)
                torvik_archive_fetch_status = "STALE_CACHE"
                torvik_archive_fetch_detail = (
                    f"Live archive unavailable; retained {len(saved_archive)} cached rows. "
                    f"{str(archive_exc)[:140]}"
                )
            except Exception as cache_exc:
                torvik_archive_fetch_detail = (
                    f"Live archive unavailable and cache invalid: {str(cache_exc)[:140]}"
                )
        else:
            torvik_archive_fetch_detail = f"Public archive unavailable: {str(archive_exc)[:180]}"
    status.append({
        "feed": "Historical Torvik daily ratings archive",
        "status": torvik_archive_fetch_status,
        "rows": len(saved_archive) if "saved_archive" in locals() and isinstance(saved_archive, pd.DataFrame) else 0,
        "detail": torvik_archive_fetch_detail,
    })
    try:
        torvik_archive_rows, torvik_archive_summary = evaluate_torvik_daily_archive_backtest(
            DATA / "schedule_history.csv", torvik_daily_archive_path
        )
    except Exception as archive_replay_exc:
        torvik_archive_rows = pd.DataFrame()
        torvik_archive_summary = {
            "status": "ERROR", "games": 0, "missing_snapshots": 0,
            "detail": str(archive_replay_exc)[:180],
        }
    torvik_archive_rows.to_csv(REPORTS / "torvik_daily_archive_backtest.csv", index=False)
    save_csv(REPORTS / "torvik_daily_archive_backtest_summary.csv", [torvik_archive_summary])
    status.append({
        "feed": "Historical Torvik daily archive walk-forward backtest",
        "status": torvik_archive_summary.get("status", "NO_DATA"),
        "rows": torvik_archive_summary.get("games", 0),
        "detail": (
            f"Settled games: {torvik_archive_summary.get('settled_games_available', 0)}; "
            f"replayed: {torvik_archive_summary.get('games', 0)}; "
            f"missing prior-day snapshots or team ratings: {torvik_archive_summary.get('missing_snapshots', 0)}; "
            f"unknown neutral-site games excluded: {torvik_archive_summary.get('unknown_neutral_site_excluded', 0)}. "
            f"V2-minus-V1 margin MAE delta: {torvik_archive_summary.get('v2_minus_v1_margin_mae')} "
            f"(95% CI {torvik_archive_summary.get('v2_minus_v1_margin_mae_ci95_low')} to "
            f"{torvik_archive_summary.get('v2_minus_v1_margin_mae_ci95_high')}); "
            f"V2-minus-V1 total MAE delta after matching HCA convention: "
            f"{torvik_archive_summary.get('v2_minus_v1_hca_neutral_total_mae')} "
            f"(95% CI {torvik_archive_summary.get('v2_minus_v1_hca_neutral_total_mae_ci95_low')} to "
            f"{torvik_archive_summary.get('v2_minus_v1_hca_neutral_total_mae_ci95_high')}); "
            f"walk-forward HCA-calibrated margin MAE: "
            f"{torvik_archive_summary.get('walk_forward_hca_adjusted_margin_mae')} "
            f"(delta vs V1 {torvik_archive_summary.get('walk_forward_hca_adjusted_margin_mae_delta_vs_v1')}, "
            f"95% CI {torvik_archive_summary.get('walk_forward_hca_adjusted_margin_mae_delta_ci95_low')} to "
            f"{torvik_archive_summary.get('walk_forward_hca_adjusted_margin_mae_delta_ci95_high')}); "
            f"V1 linear-calibrated margin MAE: "
            f"{torvik_archive_summary.get('walk_forward_v1_margin_calibration_mae')} "
            f"(delta {torvik_archive_summary.get('walk_forward_v1_margin_calibration_mae_delta_vs_v1')}, "
            f"95% CI {torvik_archive_summary.get('walk_forward_v1_margin_calibration_mae_delta_ci95_low')} to "
            f"{torvik_archive_summary.get('walk_forward_v1_margin_calibration_mae_delta_ci95_high')}); "
            f"V2 linear-calibrated margin MAE: "
            f"{torvik_archive_summary.get('walk_forward_v2_margin_calibration_mae')} "
            f"(delta {torvik_archive_summary.get('walk_forward_v2_margin_calibration_mae_delta_vs_v2')}, "
            f"95% CI {torvik_archive_summary.get('walk_forward_v2_margin_calibration_mae_delta_ci95_low')} to "
            f"{torvik_archive_summary.get('walk_forward_v2_margin_calibration_mae_delta_ci95_high')}); "
            f"V4 ridge shadow applied games: {torvik_archive_summary.get('v4_ridge_applied_games', 0)}, "
            f"margin MAE delta vs V1 {torvik_archive_summary.get('v4_ridge_margin_mae_delta_vs_v1_same_games')} "
            f"(95% CI {torvik_archive_summary.get('v4_ridge_margin_mae_delta_ci95_low')} to "
            f"{torvik_archive_summary.get('v4_ridge_margin_mae_delta_ci95_high')}), "
            f"total MAE delta vs V1 {torvik_archive_summary.get('v4_ridge_total_mae_delta_vs_v1_same_games')} "
            f"(95% CI {torvik_archive_summary.get('v4_ridge_total_mae_delta_ci95_low')} to "
            f"{torvik_archive_summary.get('v4_ridge_total_mae_delta_ci95_high')}). "
            "V4 is a prior-date, same-season ridge calibration experiment and remains shadow-only. "
            "Uses only the previous Eastern calendar day's post-game Torvik ratings snapshot; "
            "Four-Factor adjustments are excluded from this replay; no fitting or betting ROI claims."
        ),
    })

    # Measure overlap between the market archive and games with valid prior-day
    # Torvik archive predictions. This is the bridge needed to reconstruct a
    # larger historical model-vs-market selection sample after odds backfill.
    torvik_market_results = build_torvik_archive_settled_results(torvik_archive_rows)
    torvik_archive_market_match_audit = build_market_result_match_audit(
        DATA / "odds_history.csv", torvik_market_results
    )
    save_csv(
        REPORTS / "torvik_archive_market_match_audit.csv",
        torvik_archive_market_match_audit.to_dict("records"),
    )
    status.append({
        "feed": "Historical Torvik archive to market coverage",
        "status": (
            "NO_TORVIK_ARCHIVE_GAMES" if torvik_market_results.empty
            else "MATCH_REVIEW_REQUIRED"
            if torvik_archive_market_match_audit["status"].eq("MATCH_REVIEW_REQUIRED").any()
            else "AUDIT_AVAILABLE"
        ),
        "rows": len(torvik_archive_market_match_audit),
        "detail": (
            "Matches archived pregame market quotes to settled games with valid prior-day Torvik archive "
            "predictions using stable IDs and date/team fallback. This measures potential historical "
            "model-market reconstruction coverage; it does not itself create model probabilities or picks."
        ),
    })
    try:
        historical_factor_rows, historical_factor_summary = evaluate_historical_four_factor_ablation(
            backtest_rows, DATA / "espn_team_box_history.csv", season,
            minimum_games=2,
        )
    except Exception as factor_replay_exc:
        historical_factor_rows = pd.DataFrame()
        historical_factor_summary = {
            "status": "ERROR", "games": 0, "missing_factor_snapshots": 0,
            "detail": str(factor_replay_exc)[:180],
        }
    historical_factor_rows.to_csv(REPORTS / "historical_four_factor_ablation.csv", index=False)
    save_csv(REPORTS / "historical_four_factor_ablation_summary.csv", [historical_factor_summary])
    status.append({
        "feed": "Historical V2 Four-Factor feature ablation",
        "status": historical_factor_summary.get("status", "NO_DATA"),
        "rows": historical_factor_summary.get("games", 0),
        "detail": (
            f"Eligible games: {historical_factor_summary.get('games', 0)}; "
            f"missing prior-to-tip factor snapshots: {historical_factor_summary.get('missing_factor_snapshots', 0)}; "
            f"missing V2 projections: {historical_factor_summary.get('missing_v2_projection_rows', 0)}; "
            f"V5 learned-weight applied games: {historical_factor_summary.get('v5_learned_four_factor_applied_games', 0)}; "
            f"V5 margin MAE delta vs V2 base: {historical_factor_summary.get('v5_margin_mae_delta_vs_v2_base')} "
            f"(95% CI {historical_factor_summary.get('v5_margin_delta_ci95_low')} to "
            f"{historical_factor_summary.get('v5_margin_delta_ci95_high')}); "
            f"V5 total MAE delta vs V2 base: {historical_factor_summary.get('v5_total_mae_delta_vs_v2_base')} "
            f"(95% CI {historical_factor_summary.get('v5_total_delta_ci95_low')} to "
            f"{historical_factor_summary.get('v5_total_delta_ci95_high')}); "
            f"margin delta vs fixed Four-Factor weights: {historical_factor_summary.get('v5_margin_mae_delta_vs_v2_four_factor_fixed_weights')} "
            f"(95% CI {historical_factor_summary.get('v5_margin_fixed_weights_delta_ci95_low')} to "
            f"{historical_factor_summary.get('v5_margin_fixed_weights_delta_ci95_high')}); "
            f"total delta vs fixed weights: {historical_factor_summary.get('v5_total_mae_delta_vs_v2_four_factor_fixed_weights')} "
            f"(95% CI {historical_factor_summary.get('v5_total_fixed_weights_delta_ci95_low')} to "
            f"{historical_factor_summary.get('v5_total_fixed_weights_delta_ci95_high')}); "
            f"V6 adaptive margin/total deltas vs V5 fixed alpha: {historical_factor_summary.get('v6_margin_mae_delta_vs_v5_fixed_alpha')} / "
            f"{historical_factor_summary.get('v6_total_mae_delta_vs_v5_fixed_alpha')}. "
            "Applies pre-tip ESPN Four Factors; V5 fixed-alpha and V6 adaptive-alpha residual learners use earlier same-season games only; "
            "both remain shadow-only and cannot affect production picks."
        ),
    })
    try:
        ratings_replay_rows, ratings_replay_summary = evaluate_ratings_history_backtest(
            DATA / "schedule_history.csv", DATA / "ratings_history.csv",
            DATA / "team_factors_history.csv",
        )
    except Exception as replay_exc:
        ratings_replay_rows = pd.DataFrame()
        ratings_replay_summary = {
            "status": "ERROR", "games": 0, "missing_snapshots": 0,
            "detail": str(replay_exc)[:180],
        }
    ratings_replay_rows.to_csv(REPORTS / "ratings_history_backtest.csv", index=False)
    save_csv(REPORTS / "ratings_history_backtest_summary.csv", [ratings_replay_summary])
    status.append({
        "feed": "Strict as-of adjusted-ratings replay",
        "status": ratings_replay_summary.get("status", "NO_DATA"),
        "rows": ratings_replay_summary.get("games", 0),
        "detail": (
            f"Settled games available: {ratings_replay_summary.get('settled_games_available', 0)}; "
            f"games without both pre-tip team snapshots: {ratings_replay_summary.get('missing_snapshots', 0)}. "
            "Reconstructs V1 and V2 on the same settled games using each team's latest same-season ratings and Four Factors snapshots strictly before tip; "
            "reports V2 interaction fallback separately from games with complete Four Factors; "
            "no future features, parameter fitting, or market edge claims."
        ),
    })
    probability_results.to_csv(REPORTS / "backtest_probability_results.csv", index=False)
    probability_summary.to_csv(REPORTS / "backtest_probability_summary.csv", index=False)
    if probability_summary.empty:
        probability_status = "NO_SETTLED_MARKET_SNAPSHOTS"
    else:
        probability_status = (
            "EVALUATION_ONLY"
            if probability_summary["status"].eq("EVALUATION_ONLY").any()
            else "INSUFFICIENT_SAMPLE"
        )
    status.append({
        "feed": "Market probability score diagnostics",
        "status": probability_status,
        "rows": len(probability_results),
        "detail": (
            "Latest provider-captured pre-tip quote per book, collapsed to one median probability per "
            "game/model/full-game market; pushes excluded. Brier/log-loss are retrospective diagnostics only; "
            "no calibration fitting or official-card eligibility."
        ),
    })
    paired_market_comparison.to_csv(
        REPORTS / "paired_model_market_comparison.csv", index=False
    )
    calibration_bins.to_csv(
        REPORTS / "backtest_calibration_bins.csv", index=False
    )
    calibration_summary.to_csv(
        REPORTS / "backtest_calibration_summary.csv", index=False
    )
    walk_forward_calibration_detail, walk_forward_calibration_summary = (
        build_period_aware_walk_forward_calibration_evaluation(
            probability_results,
            first_half_probability_results,
            minimum_training_observations=100,
        )
    )
    walk_forward_calibration_detail.to_csv(
        REPORTS / "walk_forward_calibration_results.csv", index=False
    )
    walk_forward_calibration_summary.to_csv(
        REPORTS / "walk_forward_calibration_summary.csv", index=False
    )
    # Dedicated moneyline report: same chronological walk-forward rules, but
    # isolated from spread/total markets so probability calibration can be
    # reviewed without cross-market aggregation or accidental pooling.
    moneyline_full_game = (
        probability_results[
            probability_results["market"].astype(str).str.lower().eq("moneyline")
        ].copy()
        if "market" in probability_results.columns
        else probability_results.iloc[0:0].copy()
    )
    moneyline_first_half = (
        first_half_probability_results[
            first_half_probability_results["market"].astype(str).str.lower().eq("moneyline")
        ].copy()
        if "market" in first_half_probability_results.columns
        else first_half_probability_results.iloc[0:0].copy()
    )
    moneyline_walk_forward_detail, moneyline_walk_forward_summary = (
        build_period_aware_walk_forward_calibration_evaluation(
            moneyline_full_game,
            moneyline_first_half,
            minimum_training_observations=100,
        )
    )
    moneyline_walk_forward_detail.to_csv(
        REPORTS / "moneyline_walk_forward_calibration_results.csv", index=False
    )
    moneyline_walk_forward_summary.to_csv(
        REPORTS / "moneyline_walk_forward_calibration_summary.csv", index=False
    )
    moneyline_walk_forward_market_comparison = build_walk_forward_moneyline_market_comparison(
        moneyline_walk_forward_detail,
        market_favorite_results,
        minimum_sample=100,
    )
    moneyline_walk_forward_market_comparison.to_csv(
        REPORTS / "moneyline_walk_forward_market_comparison.csv", index=False
    )
    moneyline_oos_market_status = (
        "NO_OOS_MONEYLINE_MARKET_PAIRS"
        if moneyline_walk_forward_market_comparison.empty
        or moneyline_walk_forward_market_comparison["paired_oos_games"].sum() == 0
        else "OOS_PAIRED_EVALUATION_ONLY"
        if moneyline_walk_forward_market_comparison["status"].eq("OOS_PAIRED_EVALUATION_ONLY").any()
        else "INSUFFICIENT_SAMPLE"
    )
    status.append({
        "feed": "Moneyline walk-forward versus no-vig market (identical OOS games)",
        "status": moneyline_oos_market_status,
        "rows": int(moneyline_walk_forward_market_comparison["paired_oos_games"].sum())
        if not moneyline_walk_forward_market_comparison.empty else 0,
        "detail": (
            "Raw model, strictly-prior-date calibrated model, and no-vig market are scored on identical "
            "out-of-sample full-game moneyline observations with matching home-win outcomes. "
            "Date-block paired bootstrap intervals are reported. No production calibration map is applied."
        ),
    })
    moneyline_walk_forward_status = (
        "NO_SETTLED_MONEYLINE_PROBABILITIES" if moneyline_walk_forward_summary.empty
        else "WALK_FORWARD_EVALUATION_ONLY"
        if moneyline_walk_forward_summary["status"].eq("WALK_FORWARD_EVALUATION_ONLY").any()
        else "INSUFFICIENT_PRIOR_HISTORY"
    )
    status.append({
        "feed": "Moneyline chronological out-of-sample calibration",
        "status": moneyline_walk_forward_status,
        "rows": int(moneyline_walk_forward_summary["calibrated_observations"].sum())
        if not moneyline_walk_forward_summary.empty else 0,
        "detail": (
            "Moneyline-only reliability overlay: each target date is scored using a map fitted only on "
            "strictly earlier settled moneyline observations from the same model version and period. "
            "At least 100 prior observations and both outcome classes are required. "
            "Evaluation only; no map is applied to production probabilities or betting selections."
        ),
    })
    walk_forward_status = (
        "NO_SETTLED_PROBABILITIES" if walk_forward_calibration_summary.empty
        else "WALK_FORWARD_EVALUATION_ONLY"
        if walk_forward_calibration_summary["status"].eq("WALK_FORWARD_EVALUATION_ONLY").any()
        else "INSUFFICIENT_PRIOR_HISTORY"
    )
    status.append({
        "feed": "Chronological walk-forward calibration overlay evaluation",
        "status": walk_forward_status,
        "rows": int(walk_forward_calibration_summary["calibrated_observations"].sum())
        if not walk_forward_calibration_summary.empty else 0,
        "detail": (
            "Each target date is calibrated only from strictly earlier settled dates in the same model/market group; "
            "same-day observations are excluded from training. Minimum 100 prior observations and both outcome classes "
            "are required. Overlay is evaluation-only and is never applied to live projections or official bets."
        ),
    })
    calibration_status = (
        "NO_SETTLED_PROBABILITIES" if calibration_summary.empty
        else "INSUFFICIENT_SAMPLE"
        if calibration_summary["status"].eq("INSUFFICIENT_SAMPLE").any()
        else "REVIEW_ONLY"
    )
    status.append({
        "feed": "Probability reliability and calibration diagnostics",
        "status": calibration_status,
        "rows": int(calibration_summary["observations"].sum()) if not calibration_summary.empty else 0,
        "detail": (
            "Fixed-width reliability bins, calibration-in-the-large, diagnostic logistic slope/intercept (only when sufficiently sampled), weighted ECE, and maximum bin gap; "
            "pushes and invalid probabilities are excluded. Empty/small bins are explicitly flagged. "
            "Descriptive only: no calibration map is fitted or applied and no model promotion is authorized."
        ),
    })
    if paired_market_comparison.empty:
        paired_status = "NO_PAIRED_MARKET_OBSERVATIONS"
        paired_detail = "No exact V1/V2 paired market outcomes are available."
    else:
        paired_status = (
            "INSUFFICIENT_SAMPLE"
            if paired_market_comparison["status"].eq("INSUFFICIENT_SAMPLE").any()
            else "REVIEW_ONLY"
        )
        paired_detail = "; ".join(
            f"{row.period} {row.market}: n={int(row.paired_games)}, "
            f"V2-V1 Brier={row.v2_minus_v1_brier}"
            for row in paired_market_comparison.itertuples()
        )
        paired_detail += (
            ". Pairs require the same game, date, market, exact line and outcome; "
            "unmatched lines/outcomes are excluded. Negative Brier/log-loss deltas "
            "favor V2. Descriptive only; no fitting or model promotion."
        )
    status.append({
        "feed": "Paired V1 vs V2 market probability comparison",
        "status": paired_status,
        "rows": int(paired_market_comparison["paired_games"].sum()) if not paired_market_comparison.empty else 0,
        "detail": paired_detail,
    })
    first_half_probability_results.to_csv(
        REPORTS / "first_half_market_probability_results.csv", index=False
    )
    first_half_probability_summary.to_csv(
        REPORTS / "first_half_market_probability_summary.csv", index=False
    )
    try:
        h1_market_periods = pd.read_csv(
            DATA / "model_market_history.csv", usecols=["period"]
        )["period"].astype(str).str.lower()
        h1_market_snapshot_count = int(h1_market_periods.eq("h1").sum())
    except Exception:
        h1_market_snapshot_count = 0
    if h1_market_snapshot_count == 0:
        first_half_probability_status = "NO_H1_MARKET_QUOTES"
    elif first_half_probability_summary.empty:
        first_half_probability_status = "NO_MATCHED_SETTLED_H1_QUOTES"
    else:
        first_half_probability_status = (
            "EVALUATION_ONLY"
            if first_half_probability_summary["status"].eq("EVALUATION_ONLY").any()
            else "INSUFFICIENT_SAMPLE"
        )
    status.append({
        "feed": "First-half market probability score diagnostics",
        "status": first_half_probability_status,
        "rows": len(first_half_probability_results),
        "detail": (
            f"{h1_market_snapshot_count} archived H1 market quote snapshots; "
            f"{len(first_half_probability_results)} matched settled H1 model-market outcomes. "
            "Uses provider-captured pre-tip quotes and schema-validated ESPN period-1 "
            "halftime results; one median probability per game/model/market and exact "
            "line across books; pushes excluded. Diagnostic only, not calibration "
            "fitting or official-card authorization."
        ),
    })
    save_csv(REPORTS / "backtest_results.csv", backtest_rows.to_dict("records"))
    save_csv(REPORTS / "backtest_summary.csv", [backtest_summary])
    save_csv(REPORTS / "backtest_diagnostics.csv", backtest_diagnostics.to_dict("records"))
    save_csv(REPORTS / "selective_winner_accuracy.csv", selective_winner_diagnostics.to_dict("records"))
    save_csv(REPORTS / "market_favorite_benchmark.csv", market_favorite_results.to_dict("records"))
    save_csv(REPORTS / "market_favorite_benchmark_summary.csv", market_favorite_summary.to_dict("records"))
    save_csv(REPORTS / "paired_market_winner_comparison.csv",
             paired_market_winner_comparison.to_dict("records"))
    save_csv(REPORTS / "backtest_outliers.csv", backtest_outliers.to_dict("records"))
    status.append({
        "feed": "Out-of-sample model backtest",
        "status": backtest_summary.get("status", "NO_DATA"),
        "rows": backtest_summary.get("games", 0),
        "detail": "First pregame projection per game is preserved; report includes margin/total errors. No model parameter fitting occurs. Minimum 100 settled games before calibration review.",
    })
    clv_updates = update_clv_all(now)
    status.append({
        "feed":"Pre-tip CLV tracking",
        "status":"UPDATED" if clv_updates else "WAITING",
        "rows":clv_updates,
        "detail":"Uses the latest available pre-tip snapshot, not a guaranteed true close; records snapshot time and CLV units in tracker rows.",
    })
    model_market_clv, model_market_clv_summary = build_model_market_clv(
        DATA / "model_market_history.csv"
    )
    model_market_clv.to_csv(REPORTS / "model_market_clv_results.csv", index=False)
    model_market_clv_summary.to_csv(REPORTS / "model_market_clv_summary.csv", index=False)
    model_clv_status = (
        "NO_QUALIFYING_CLOSE_SNAPSHOTS" if model_market_clv_summary.empty
        else "INSUFFICIENT_SAMPLE"
        if model_market_clv_summary["status"].eq("INSUFFICIENT_SAMPLE").any()
        else "REVIEW_ONLY"
    )
    status.append({
        "feed": "Model-market CLV diagnostics",
        "status": model_clv_status,
        "rows": int(model_market_clv_summary["observations"].sum()) if not model_market_clv_summary.empty else 0,
        "detail": (
            "Positive-edge side only; first captured quote versus latest same-book pre-tip snapshot within 60 minutes. "
            "No-vig probabilities require paired opposite-side prices at the same timestamp and line. "
            "Not a verified true close, not a placed-bet record, and not ROI."
        ),
    })
    settled = settle_all()
    performance = performance_summary()
    user_ticket_path = TRACKER / "user_placed_tickets.csv"
    user_ticket_rows = (
        pd.read_csv(user_ticket_path).fillna("").to_dict("records")
        if user_ticket_path.exists() else []
    )
    legacy_path = TRACKER / "legacy_summary.csv"
    legacy_summary = pd.read_csv(legacy_path).to_dict("records") if legacy_path.exists() else []
    save_csv(REPORTS / "performance.csv", performance)
    status.append({"feed":"Tracker settlement","status":"OK","rows":len(settled),"detail":"Only settled picks with verified final scores; B-tier remains 0u unless marked placed_by_user"})
    candidate_pool = build_candidate_pool(evaluations)
    parlay_candidates = build_two_leg_parlay_candidates(candidate_pool)
    save_csv(REPORTS / "parlay_candidates.csv", parlay_candidates)
    status.append({
        "feed": "Two-leg parlay payout diagnostics",
        "status": "ASSUMPTION_ONLY_NOT_CALIBRATED" if parlay_candidates else "NO_ELIGIBLE_PAIRS",
        "rows": len(parlay_candidates),
        "detail": "Pairs use one V1 likely-winner outcome per distinct game. Combined odds and break-even are arithmetic; joint probability is an uncalibrated independence assumption, not a verified edge or bet recommendation.",
    })

    # Seed the persistent human queue with exact market candidates after
    # evaluations exist. Rows remain unreviewed until a human explicitly acts.
    analyst_review_path = REPORTS / "analyst_review_queue.csv"
    prior_analyst_reviews = (
        pd.read_csv(analyst_review_path, dtype=str).fillna("").to_dict("records")
        if analyst_review_path.exists() else []
    )
    analyst_review_queue = merge_analyst_review_queue(
        build_analyst_review_queue(investigative_rows, candidate_pool), prior_analyst_reviews
    )
    save_csv(analyst_review_path, analyst_review_queue)

    # Only explicit structured analyst decisions become immutable ledger events.
    review_events, review_event_issues = build_review_recommendation_events(analyst_review_queue)
    ledger_result = append_recommendation_events(
        TRACKER / "recommendation_events.csv", review_events
    )
    status.append({
        "feed": "Human analyst review queue",
        "status": "PENDING_HUMAN_REVIEW" if analyst_review_queue else "NO_SCHEDULED_GAMES",
        "rows": len(analyst_review_queue),
        "detail": (
            "Game-level review plus one row per collected market quote. Candidate rows remain "
            "NOT_REVIEWED until a human classifies them; prior analyst-entered fields persist. "
            "Exact quote provenance is prefilled from collected source rows, never inferred."
        ),
    })
    status.append({
        "feed": "Explicit analyst recommendation ledger publication",
        "status": "OK" if not review_event_issues else "REVIEW_ROWS_NEED_CORRECTION",
        "rows": ledger_result["appended"],
        "detail": (
            f"Appended {ledger_result['appended']} immutable analyst recommendation event(s); "
            f"{ledger_result['duplicates']} exact replay(s) ignored; "
            f"{len(review_event_issues)} explicit decision row(s) need correction. "
            + ("Issues: " + " | ".join(item["issue"] for item in review_event_issues[:5])
               if review_event_issues else "No validation issues.")
        ),
    })
    recommendation_ledger_path = TRACKER / "recommendation_events.csv"
    recommendation_events = (
        pd.read_csv(recommendation_ledger_path, dtype=str).fillna("").to_dict("records")
        if recommendation_ledger_path.exists() else []
    )
    recommendation_performance, recommendation_detail = build_recommendation_performance(
        recommendation_events
    )
    save_csv(REPORTS / "recommendation_performance.csv", recommendation_performance)
    save_csv(REPORTS / "recommendation_performance_detail.csv", recommendation_detail)
    status.append({
        "feed": "Recommendation category performance",
        "status": "OK" if recommendation_events else "NO_RECOMMENDATION_EVENTS",
        "rows": len(recommendation_detail),
        "detail": (
            "One row per recommendation_id using the latest recorded recommendation snapshot; "
            "later settlements/corrections/withdrawals are applied chronologically. "
            "Win rate and recorded-unit ROI are separate; incomplete stake/profit data leaves ROI blank. "
            "User-placed tickets remain in their separate ticket-level tracker."
        ),
    })
    legacy_recommendation_audit = build_legacy_recommendation_migration_audit(TRACKER)
    save_csv(
        REPORTS / "legacy_recommendation_migration_audit.csv",
        legacy_recommendation_audit.to_dict("records"),
    )
    legacy_ready = int(
        legacy_recommendation_audit["migration_status"].eq("READY_FOR_REVIEW").sum()
    ) if not legacy_recommendation_audit.empty else 0
    legacy_blocked = int(
        legacy_recommendation_audit["migration_status"].str.startswith("BLOCKED").sum()
    ) if not legacy_recommendation_audit.empty else 0
    status.append({
        "feed": "Legacy recommendation ledger migration audit",
        "status": (
            "NO_LEGACY_RECOMMENDATIONS" if legacy_recommendation_audit.empty
            else "READY_FOR_REVIEW" if legacy_blocked == 0
            else "BLOCKED_MISSING_PROVENANCE"
        ),
        "rows": int(len(legacy_recommendation_audit)),
        "detail": (
            f"{legacy_ready} legacy official/B-tier row(s) have complete validated provenance; "
            f"{legacy_blocked} row(s) are blocked. Missing quote timestamps or recommendation "
            "record times are never reconstructed from closing-line snapshots or free-text notes. "
            "User-placed tickets are intentionally excluded and remain separate."
        ),
    })
    candidate_pool_rows = [
        {"candidate_group": group, **candidate}
        for group, rows in candidate_pool.items()
        for candidate in rows
    ]
    save_csv(REPORTS / "candidate_pool.csv", candidate_pool_rows)
    render_report(REPORTS / "daily_report.md", games, odds_rows, projections, evaluations, split_rows, divergence, movement, status, performance, availability_rows, backtest_summary, legacy_summary, investigative_rows, decision_ledger, market_quality_rows, backtest_diagnostics.to_dict("records"), user_ticket_rows, backtest_outliers.to_dict("records"), market_probability_summary.to_dict("records"), ratings_replay_summary,
                  alternate_paired_market_comparison.to_dict("records"),
                  analyst_review_queue=analyst_review_queue, candidate_pool=candidate_pool, parlay_candidates=parlay_candidates, recommendation_performance=recommendation_performance, recommendation_detail=recommendation_detail, bet_selection_backtest=bet_selection_summary.to_dict("records"), bet_selection_slices=bet_selection_slices.to_dict("records"), walk_forward_selection=walk_forward_selection_summary.to_dict("records"), market_result_match_audit=market_result_match_audit.to_dict("records"), bet_selection_freshness_sensitivity=bet_selection_freshness_sensitivity.to_dict("records"), torvik_archive_market_match_audit=torvik_archive_market_match_audit.to_dict("records"))
    print(f"Settled picks this run: {len(settled)}")
    print(f"Generated report: {REPORTS / 'daily_report.md'}")

if __name__ == "__main__":
    main()

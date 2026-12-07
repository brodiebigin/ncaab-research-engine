from datetime import datetime, timezone
from pathlib import Path
import re
import pandas as pd

def _table(rows):
    if not rows:
        return "_No verified rows available._"
    return pd.DataFrame(rows).to_markdown(index=False)

def _number(value, default=0.0):
    try:
        number = float(value)
        return number if pd.notna(number) else default
    except (TypeError, ValueError):
        return default


def render_report(path: Path, games, odds, projections, evaluations, splits, divergence, movement, status, performance, availability=None, backtest_summary=None, legacy_summary=None, investigative_research=None, decision_ledger=None, market_quality=None, backtest_diagnostics=None, user_tickets=None, backtest_outliers=None, market_probability_summary=None, ratings_history_summary=None, alternate_paired_market_comparison=None, analyst_review_queue=None, candidate_pool=None, recommendation_performance=None, recommendation_detail=None, parlay_candidates=None, bet_selection_backtest=None, bet_selection_slices=None, walk_forward_selection=None, market_result_match_audit=None, bet_selection_freshness_sensitivity=None, torvik_archive_market_match_audit=None):
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pregame_count = sum(1 for p in projections if str(p.get("pregame_eligible", True)).lower() in ("true", "1", "yes"))
    started_count = len(projections) - pregame_count
    alternate_evaluations = [x for x in evaluations if x.get("is_alternate_line")]
    candidates = [x for x in evaluations if x.get("classification") == "research candidate"]
    candidates.sort(key=lambda x: _number(x.get("expected_value_per_unit")), reverse=True)
    review_rows = [x for x in evaluations if x.get("classification") == "REVIEW_MODEL_MARKET_GAP"]
    review_rows.sort(key=lambda x: (_number(x.get("model_market_gap_points")), _number(x.get("model_market_gap_probability"))), reverse=True)
    other_rows = [x for x in evaluations if x.get("classification") not in ("research candidate", "REVIEW_MODEL_MARKET_GAP")]
    report_limit = 30
    current_v2_models = sorted({
        str(p.get("v2_model")).strip()
        for p in projections
        if str(p.get("pregame_eligible", True)).lower() in ("true", "1", "yes")
        and p.get("v2_model")
    })
    current_v2_settled_games = 0
    for version in current_v2_models:
        slug = re.sub(r"[^a-z0-9]+", "_", version.lower()).strip("_") or "unknown"
        current_v2_settled_games += int(_number(
            (backtest_summary or {}).get(f"v2_version_{slug}_games")
        ))
    current_v2_label = ", ".join(current_v2_models) if current_v2_models else "not available"
    evaluated_v2_label = (backtest_summary or {}).get(
        "experimental_v2_latest_version", "not yet evaluated"
    )
    evaluated_v2_games = int(_number(
        (backtest_summary or {}).get(
            "experimental_v2_latest_version_games",
            (backtest_summary or {}).get("experimental_v2_games"),
        )
    ))
    candidate_tier_counts = {}
    for row in decision_ledger or []:
        tier = str(row.get("candidate_tier") or "UNCLASSIFIED")
        candidate_tier_counts[tier] = candidate_tier_counts.get(tier, 0) + 1
    candidate_funnel = [
        {"candidate_tier": tier, "count": count}
        for tier, count in sorted(candidate_tier_counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    parts = [
        "# NCAA Division I Men's Basketball — Research Report", "",
        f"Generated: {now}", "",
        (
            f"> Research output only. V1 has {int(_number((backtest_summary or {}).get('games')))} settled pregame games and remains uncalibrated; "
            f"latest evaluated V2 version {evaluated_v2_label} has {evaluated_v2_games} paired settled games. "
            f"Current slate V2 model: {current_v2_label} ({current_v2_settled_games} settled games for this version); it remains diagnostic only. "
            "Neither sample establishes a verified betting edge. Do not treat raw model EV as a verified edge."
        ), "",
        "## Data health", _table(status), "",
        "## Full-slate coverage", f"- Games with ratings-based projections: {len(projections)}",
        f"- Pregame-eligible projections: {pregame_count}",
        f"- Already-started projections excluded from pregame EV/backtesting: {started_count}",
        f"- Games returned by odds provider: {len(games)}", f"- Normalized sportsbook price rows: {len(odds)}", "",
        "## Independent matchup projections", _table(projections), "",
        "## Pregame V1 vs V2 projection comparison",
        _table([{
            "game_id": p.get("game_id"), "matchup": f"{p.get('home_team')} vs {p.get('away_team')}",
            "V1 margin": p.get("projected_margin_home"), "V2 margin": p.get("v2_projected_margin_home"),
            "V2 minus V1 margin": (round(float(p.get("v2_projected_margin_home")) - float(p.get("projected_margin_home")), 2)
                                  if p.get("v2_projected_margin_home") is not None else None),
            "V1 total": p.get("projected_total"), "V2 total": p.get("v2_projected_total"),
            "V2 minus V1 total": (round(float(p.get("v2_projected_total")) - float(p.get("projected_total")), 2)
                                  if p.get("v2_projected_total") is not None else None),
            "pregame eligible": p.get("pregame_eligible"),
        } for p in projections if str(p.get("pregame_eligible", True)).lower() in ("true", "1", "yes")]),
        "Full market-by-market V1/V2 evaluations are archived separately; these are projections, not official betting picks.", "",
        "## Game-by-game investigative / situational research",
        "This is an evidence ledger, not a substitute for source-backed human handicapping. Rest and historical tip-time performance are calculated from completed games in the NCAA season archive; the time bucket reflects the feed's Eastern-time clock, not each team's biological local time. Comparable-opponent results use current-season opponent efficiency profiles and are descriptive, not historical pregame ratings. Four Factors (eFG%, turnover, rebounding, and free-throw rate) are collected from Bart Torvik when valid, with freshness-checked ESPN/SportsDataverse team-game box scores as a fallback. ESPN factors are derived from completed paired team boxes strictly before the run's as-of time, require at least two games per team, and are shrunk toward zero by sample size. Experimental V2 applies capped matchup adjustments only when both teams have complete factor rows; the coefficients are transparent research priors, not learned or validated weights. Historical feature snapshots are timestamped for future as-of testing; current team-season summaries must not be mistaken for historical game-date values. Free Torvik player-season profiles can add minute-share, usage, offensive-rating and BPM context to an availability alert only when player and team identities match exactly; those season values are not tonight's expected minutes or a quantified injury adjustment. Travel remains unknown until verified team and venue coordinates are available. Coaching/tactical research still requires source-backed review. This machine-generated dossier is a supporting evidence layer, not a completed human qualitative handicap; use the required protocol in research/qualitative_research_protocol.md to finish each matchup. No qualitative factor automatically changes V1 or V2 projections.",
        _table(investigative_research or []),
        "Full CSV: reports/investigative_research.csv. Unknown fields must be researched; they must not be interpreted as neutral or all-clear.",
        "## Human analyst review queue",
        f"- Scheduled games awaiting explicit human review: {sum(1 for row in (analyst_review_queue or []) if row.get('review_status') == 'NOT_REVIEWED')}",
        "- One row per scheduled matchup is written to reports/generated/analyst_review_queue.csv. Blank fields are not a pass, not an all-clear, and not evidence of a completed handicap.",
        "- Before official approval, complete the matchup thesis, availability/rotation assessment, tactical interaction, strongest countercase, invalidation conditions, exact executable market/price, playable limit, confidence, decision, and source URLs/timestamps.",
        _table((analyst_review_queue or [])[:30]),
        "## Required qualitative handicapping protocol", "Complete the source-backed injury, travel, tip-time, comparable-matchup, coaching/tactical, schedule, and market review for every game using research/qualitative_research_protocol.md. A projection or positive EV row alone does not mean a game is fully handicapped.", "",
        "## Historical bet-selection backtest — full-game markets",
        "This tests the selection process rather than game-winner accuracy. It evaluates an all-market pool, each market independently, and each market/decimal-price-band pool. Top-5/10/20-per-slate and probability-threshold rules are applied separately inside each pool, with at most one selection per game in that pool. Each line uses quotes captured within 60 minutes of tip, the most widely quoted exact line, and the best recorded decimal price across books. Extreme-price moneylines below 1.10 decimal are excluded; first-half markets are excluded because verified half-time results are unavailable. Win rate and flat-stake ROI are separate. A separate walk-forward report chooses each rule using only earlier dates and scores the next date. Results remain diagnostic until sample and date requirements are met.",
        _table((bet_selection_backtest or [])[:100]),
        "",
        "### Quote-freshness sensitivity",
        "The 60-minute window is the primary executable-quote rule. The 120- and 180-minute windows are diagnostics to quantify how much coverage and selection results change when the freshness filter is relaxed; they are not promoted to the primary rule.",
        _table((bet_selection_freshness_sensitivity or [])[:150]),
        "",
        "### Market-by-market and executable-price-band diagnostics",
        "These descriptive slices separate spreads, game totals, home/away team totals, and moneylines by side and best recorded decimal price. They report win-rate intervals and flat-stake ROI separately. Small samples are not evidence of a repeatable edge.",
        _table((bet_selection_slices or [])[:200]),
        "",
        "### Archived market quote to settled-result matching audit",
        "Stable game IDs are preferred; date and unordered team names are used only as a unique fallback. Historical snapshot timestamps and live observation timestamps are used as archive observation times. This is coverage, not bet eligibility.",
        _table((market_result_match_audit or [])[:100]),
        "",
        "### Historical Torvik archive to market coverage",
        "This separate audit matches archived market quotes to settled games with valid prior-day Torvik archive predictions. It measures the potential historical model-market reconstruction sample; it does not create model probabilities or betting picks.",
        _table((torvik_archive_market_match_audit or [])[:100]),
        "",
        "### Chronological walk-forward selection validation",
        "For each held-out slate date, the rule is chosen using only earlier dates. This table reports out-of-sample holdout results; insufficient training or holdout samples are explicitly labeled.",
        _table((walk_forward_selection or [])[:100]),
        "",
        "## Price-aware betting candidate rankings (not approved bets)",
        "The primary betting-candidate list ranks priced spread, total, and moneyline selections by estimated win probability, then raw EV. Model probabilities are uncalibrated and raw EV is not a verified edge. Moneylines shorter than 1.10 decimal odds (approximately -1000 or more expensive) remain visible in the likely-winner and full-market data, but are separated from straight-bet candidates so an extreme favorite is not mistaken for a worthwhile wager. This is a transparent reporting rule, not a claim that all prices above the threshold are good bets.",
        "### Ranked priced betting candidates — win probability first",
        _table((candidate_pool or {}).get("betting_candidates", [])[:60]),
        "### Extreme-price moneylines — likely outcomes, not straight-bet picks",
        _table((candidate_pool or {}).get("extreme_price_moneylines", [])[:60]),
        "",
        "## Winner-first candidate rankings (not approved bets)",
        "These lists intentionally retain short-priced likely winners and parlay-leg candidates even when straight-bet raw EV is negative. Current model probabilities are uncalibrated. Every candidate remains subject to independent matchup review and exact-price verification.",
        "### Likely winners — raw model win-probability ranking",
        _table((candidate_pool or {}).get("likely_winners", [])[:60]),
        "### Parlay-leg candidates — high win-probability outcomes",
        _table((candidate_pool or {}).get("parlay_legs", [])[:60]),
        "### Two-leg parlay payout diagnostics — not approved tickets",
        "Pairs use one V1 likely-winner outcome per distinct game. Combined prices and break-even rates are arithmetic only. The probability product assumes independence and uses uncalibrated model probabilities; raw assumption EV is not a verified edge. Do not use this table as a staking instruction.",
        _table((parlay_candidates or [])[:20]),
        "### Best straight-bet research candidates — raw EV ranking (all signs retained)",
        _table((candidate_pool or {}).get("straight_bets", [])[:60]),
        "### Underdogs",
        _table((candidate_pool or {}).get("underdogs", [])[:60]),
        "### Full-game and team totals",
        _table((candidate_pool or {}).get("totals", [])[:60]),
        "### First-half markets",
        _table((candidate_pool or {}).get("first_half", [])[:60]),
        "Full unfiltered candidate pool: reports/generated/candidate_pool.csv. These rankings are candidate discovery, not official picks, and do not remove any matchup from independent research.",
        "",
        "## Candidate discovery and official decision gates",
        "Candidate discovery is intentionally separate from official approval. `B_TIER_RESEARCH` preserves a positive raw-EV candidate when the quote is fresh and a pregame projection exists, even if secondary research remains incomplete. `WATCHLIST_REPRICE_REQUIRED` preserves a candidate whose quote is stale or unverified. `WATCHLIST_NO_MARKET_QUOTE` preserves a pregame projection when no usable sportsbook line exists; no edge or EV is claimed. `research_gaps` are follow-up work, not automatic candidate deletion. Official authorization remains fail-closed while calibration and essential evidence gates are unmet.",
        "### Candidate discovery funnel", _table(candidate_funnel), "",
        "V1 remains the protected baseline. This queue prioritizes markets for deeper work; raw EV is not a verified edge. The model-market queue is not the final handicap. A model PASS does not close independent matchup review; stale/missing prices require repricing but do not erase the matchup thesis. Uncalibrated raw EV is not verified edge. Human recommendations require a separately documented matchup thesis, opposing case, material-availability review, and exact executable price.",
        _table((decision_ledger or [])[:40]),
        "Full decision ledger: reports/generated/decision_ledger.csv. Review blockers before any wager; a model PASS is only that model's result, while independent matchup research remains a separate decision route.", "",
        "## Recommendation performance — one record per recommendation",
        "This ledger view separates likely-winner/parlay-leg hit rate from straight-bet and bucket results. It does not infer missing settlements, stakes, or profits. ROI is shown only when every settled recommendation in the group has recorded stake and net profit; user-placed parlays remain in the separate ticket-level tracker.",
        _table(recommendation_performance or []),
        "Recommendation-level detail: reports/generated/recommendation_performance_detail.csv.",
        _table((recommendation_detail or [])[-40:]), "",
        "## Performance tracker (legacy settlement buckets)", _table(performance), "",
        "## User-placed ticket outcomes — ticket-level",
        (
            _table([{
                "date": row.get("date"), "ticket_id": row.get("ticket_id"),
                "ticket_type": row.get("ticket_type"), "description": row.get("description"),
                "result": row.get("result"), "leg_results": row.get("leg_results"),
                "stake_units": row.get("stake_units"), "ticket_odds": row.get("ticket_odds"),
                "ticket_price_text": row.get("ticket_price_text"), "profit_units": row.get("profit_units"),
                "leg1_closing_line": row.get("leg1_closing_line"), "leg1_clv": row.get("leg1_clv"),
                "leg1_clv_type": row.get("leg1_clv_type"),
                "leg2_closing_line": row.get("leg2_closing_line"), "leg2_clv": row.get("leg2_clv"),
                "leg2_clv_type": row.get("leg2_clv_type"),
                "leg3_closing_line": row.get("leg3_closing_line"), "leg3_clv": row.get("leg3_clv"),
                "leg3_clv_type": row.get("leg3_clv_type"),
                "leg4_closing_line": row.get("leg4_closing_line"), "leg4_clv": row.get("leg4_clv"),
                "leg4_clv_type": row.get("leg4_clv_type"),
            } for row in (user_tickets or [])[-20:]])
            if user_tickets else "No user-placed tickets have been recorded."
        ),
        "Tickets are counted once, not once per leg. Missing stake or combined ticket odds means profit and ROI are unknown, not zero.", "",
        "## Historical tracker baseline (user-reported aggregates; not pick-level verified)",
        (_table(legacy_summary) if legacy_summary else "No legacy aggregate history imported."), "",

        "## Out-of-sample model backtest",
        (_table([backtest_summary]) if backtest_summary else "No backtest summary available. Predictions are preserved before tip and graded against later final scores."),
        "V1 is the protected baseline. V2 is compared only on games with both valid pregame snapshots. The current sample is descriptive and too small for calibration or weight changes.", "",
        "## Leakage-safe walk-forward V1/V2 replay",
        (_table([ratings_history_summary]) if ratings_history_summary else "No strict as-of ratings/Four Factors replay summary available."),
        "This replay rebuilds both models from the latest same-season ratings and Four Factors snapshots strictly before each game's tip. Negative V2-minus-V1 MAE deltas favor V2. The Four Factors subset compares both models on the same feature-complete games. Pre-archive games are not backfilled from current ratings; fewer than 100 eligible games remains insufficient for calibration or promotion.", "",
        "## Model error diagnostics — descriptive segments",
        (_table((backtest_diagnostics or [])[:60]) if backtest_diagnostics else "No segmented diagnostics available yet."),
        "Segments cover Eastern-listed tip-time buckets, absolute projected-margin bands, and projected-total bands. Each segment reports its own sample size; fewer than 30 games is explicitly below the minimum interpretation threshold. These are diagnostic descriptions, not betting rules.", "",
        "## Largest settled projection misses — review queue",
        (_table((backtest_outliers or [])[:40]) if backtest_outliers else "No settled projection outliers are available yet."),
        "Errors are actual minus projected. These rows prioritize investigation of unusual misses; they do not justify changing V1 or V2 parameters on a small sample.", "",
        "## Market probability score diagnostics — featured markets",
        _table([row for row in (market_probability_summary or []) if row.get("market_variant", "main") == "main"][:60]),
        "Scores use the latest provider-captured pre-tip quote per book, collapsed to one median observation per game/model/featured market. Pushes are excluded. Lower Brier score and log loss are better; fewer than 100 observations per market is insufficient for interpretation. These diagnostics do not calibrate probabilities or authorize official bets.", "",
        "## Alternate-market V1 vs V2 paired comparison",
        _table((alternate_paired_market_comparison or [])[:60]),
        "V1 and each named V2 version are compared only on identical alternate market lines and settled outcomes. Different V2 model versions remain separate; samples below 100 paired games are descriptive only.", "",
        "## Alternate-market probability diagnostics — separate sample",
        _table([row for row in (market_probability_summary or []) if row.get("market_variant") == "alternate"][:60]),
        "Alternate spreads/totals are scored separately from featured lines so they cannot inflate or distort the main-market calibration sample. Full detail: reports/generated/alternate_market_probability_results.csv. Alternate-line samples remain diagnostic and do not authorize wagers.", "",

        "## Market movement since previous engine snapshot", _table(movement), "",
        "## Cross-book market quality — observed provider sample",
        "Provider capture timestamps are distinguished from engine-observation timestamps. Stale and unknown quotes remain visible but are excluded from current best-price and consensus calculations. Coverage and dispersion describe only the observed sample; they are not proof of market-wide consensus, sharp action, steam, or whale wagers.",
        _table((market_quality or [])[:60]),
        "Full CSV: reports/generated/market_quality.csv.", "",
        "## Positive-EV research candidates (NOT official picks)",
        f"Showing the top {min(report_limit, len(candidates))} of {len(candidates)} rows; complete evaluations are in reports/generated/evaluations.csv.",
        _table(candidates[:report_limit]), "",
        "## Alternate spread and total market evaluations",
        "Alternate lines are sourced only when the optional event-scoped The Odds API retrieval is enabled. Each row retains the book, exact selected-side line, price, provider timestamp, and model version. These are candidate prices for independent review, not automatic bets.",
        _table(sorted(alternate_evaluations, key=lambda x: _number(x.get("expected_value_per_unit")), reverse=True)[:report_limit]),
        f"Alternate quote rows captured: {len(alternate_evaluations)}. Set THE_ODDS_API_ALTERNATES_ENABLED=1 and optionally THE_ODDS_API_ALTERNATES_MAX_EVENTS (default 8, maximum 20) to enable bounded retrieval. Each event request consumes additional provider quota.", "",
        "## Large model-market disagreements — manual review required",
        f"Showing the top {min(report_limit, len(review_rows))} of {len(review_rows)} rows; these are review flags, not automatic bets.",
        _table(review_rows[:report_limit]), "",
        "## Other evaluated markets",
        f"{len(other_rows)} additional market evaluations are retained in reports/generated/evaluations.csv.", "",
        "## Aggregate betting splits", _table(splits), "",
        "## Money-share divergence watch (aggregate splits only)", _table(divergence), "",
        "## Availability / injuries and public status alerts",
        "Tip-Off Status covers selected conferences only. Secondary notes are labeled unofficial; every entry retains its source link and timestamp. These alerts are not automatically converted into player-rating adjustments.",
        (("Availability unknown: ESPN injury feed failed. Do not infer player availability from missing data.")
         if any(x.get("feed") == "ESPN MBB injuries" and x.get("status") == "ERROR" for x in status)
         else (_table(availability) if availability else
               "No injuries were listed by the connected ESPN feed. ESPN men's college basketball injury coverage is sparse; an empty feed does not confirm players are available. Verify key rotation players before staking.")), "",
        "## Official betting card",
        "The automated model does not issue official recommendations or claim calibrated edge. The human analyst may publish a separate official card after independent matchup review, opposing-case review, material-availability assessment, and exact current-price verification.", "",
        "## Signal interpretation",
        "- Divergence watch flags either money share at least 15 percentage points above ticket share OR ticket share at least 15 points above money share; these are aggregate public splits, not verified whale tickets.",
        "- No paid large-wager or individual whale-ticket endpoint is used by this project.",
        "- Movement here is only the change between engine snapshots, not a true opener-to-current history.",
        "- Missing markets and missing injury reports are never guessed.", ""
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")

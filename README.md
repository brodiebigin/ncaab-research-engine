# NCAAB Research Engine

Automated NCAA Division I men's basketball research pipeline.

## Free-tier data sources
- NCAA.com daily D-I men's scoreboard through the public NCAA API proxy.
- ESPN public men's college basketball scoreboard as an independent schedule/results cross-check; partial secondary feeds are not allowed to expand the canonical slate.
- Bart Torvik season ratings CSV: adjusted offense, adjusted defense, adjusted tempo and team ratings; no key required.
- Bart Torvik Four Factors and player advanced profiles: free public CSV exports; the player endpoint may return 403, so source availability is monitored.
- ESPN men's college basketball player and team box scores mirrored by [SportsDataverse hoopR-mbb-data](https://github.com/sportsdataverse/hoopR-mbb-data): public GitHub release asset, no API key, CC BY 4.0. The engine checks both player-box and team-box GitHub updated_at timestamps and rejects the fallback if either is older than 48 hours; source ages over 24 hours are explicitly marked stale and block confidence in an availability/profile match. Attribution: hoopR-mbb-data / SportsDataverse; upstream source ESPN. [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).
- HoopsAPI NCAA odds: free tier advertises 10 requests/day; API key required.
- Playbook API aggregate betting splits: free tier advertises 500 requests/month; API key required.
- No paid individual large-wager feed is used. Aggregate money-share divergence is not a verified whale ticket.

## Outputs
- Independent baseline score, margin, total and tempo projections.
- Full-game and first-half spread/total evaluation where prices exist.
- Model probability, break-even probability, estimated edge and EV per unit.
- Snapshot-to-snapshot line movement (not opener-to-current history).
- NCAA-vs-ESPN schedule reconciliation, schedule-vs-odds coverage, team-rating coverage and missing-game reports.
- Persistent prior-day results archive, wager settlement, and first-projection-per-game out-of-sample backtest.
- Append-only `data/first_half_history_v2.csv` records ESPN period-1 halftime scores with explicit provenance (the original period-sum archive is preserved at `data/first_half_history_quarantined_period_sum_invalid.csv`); separate `first_half_market_probability_results.csv` and `first_half_market_probability_summary.csv` report H1 market diagnostics without mixing them into full-game scores. The latest production run matched 172 H1 model-market outcomes from 6,496 archived quote snapshots; each V1/V2 market category has only 21–22 observations, so metrics remain diagnostic and uncalibrated pending further prospective samples. `paired_model_market_comparison.csv` reports exact-paired V1/V2 probability scoring by market and period, requiring identical game, market, line, and settled outcome; samples below 100 remain insufficient.
- `reports/generated/backtest_diagnostics.csv` segments V1 and paired V2 margin/total errors by listed tip-time bucket, projected margin and projected total; segment sample sizes and a minimum interpretation threshold are shown.
- `tracker/user_placed_tickets.csv` stores parlays as one ticket with leg-level settlement detail, so parlay legs are never counted as separate wagers.
- A separate experimental efficiency-interaction model, compared against the original baseline rather than silently replacing it.
- Append-only `data/model_market_history.csv` preserves every V1/V2 market evaluation by game, book, market, side, line, price and capture timestamp; identical snapshots are deduplicated.
- `reports/generated/model_comparison.csv` records paired V1/V2 pregame score, margin and total projections for each eligible game, with the differences shown in the daily report.
- ESPN public injury endpoint output when available; its coverage is sparse and an empty feed is not confirmation of player availability.
- Tip-Off Status public RSS availability-change monitor for selected conferences; unofficial notes are labeled, source links/timestamps are retained, and alerts are not automatically applied to player projections.
- Aggregate ticket-share vs money-share divergence watch.
- Game-by-game investigative research dossier: NCAA season-to-date game logs, archived rest-day and tip-time results, current-season comparable-opponent style summaries, matched availability alerts, matchup efficiency context, and explicit unknowns for travel and tactical research.
- Free Bart Torvik Four Factors and shooting-profile context (offensive/defensive eFG%, turnover rate, rebounding, free-throw rate, and three-point attempt rate), kept descriptive and separate from V1 projections.
- Player-season profiles: Bart Torvik is primary when available; otherwise a fresh CC BY 4.0 ESPN/SportsDataverse player-box fallback supplies minutes share, a box-score-derived usage estimate using matched team-box totals, starts, recent minutes, and shooting/box-score context. Usage percentages with low sample or out-of-range values are withheld; per-40 possessions-used volume is retained separately. ESPN injury alerts are joined by exact athlete and team IDs; other alerts require exact normalized player and team identity. The ESPN fallback does not invent BPM/offensive rating, expected minutes, injury impact, or point adjustments.
- Integrated V1-first decision ledger: market-level research queue, price freshness checks, model/market disagreement flags, evidence blockers, and explicit prohibition on promoting uncalibrated raw EV into official picks.
- Separate official, B-tier, user-placed, whale-signal and performance ledgers.
- Automatic grading when final scores are supplied by the NCAA scoreboard.

## Integrated research and decision operation
The decision ledger is a research-prioritization layer, not a betting-card generator. Cross-feed joins preserve ordered home/away identity; a reversed fixture is deliberately left unmatched rather than risking a home-court or spread-sign error. It reconciles sportsbook and NCAA game identifiers using the canonical home/away team pair and the projection engine's team-alias registry when provider IDs or display names differ. It keeps V1 as the protected baseline, treats V2 as diagnostic, and reports why a market is blocked (uncalibrated probabilities, incomplete player/tactical review, unknown travel/venue context, stale or untimestamped price, or model/market disagreement). It does not convert subjective research into point adjustments. Full factor coverage, evidence provenance, and promotion rules are documented in [the evidence and decision architecture](research/evidence_and_decision_architecture.md). Actual source coverage and gaps are tracked in the [capability register](research/capability_coverage_register.md).

## Qualitative handicapping standard
The daily engine's situational CSV is supporting evidence, not a completed qualitative handicap. Every matchup must still receive source-backed review of availability and player impact, travel/rest/local tip time, current-season comparable opponents, coaching/tactical interaction, venue/schedule context, and market behavior. Follow [the required qualitative research protocol](research/qualitative_research_protocol.md). Unknowns remain unknown; qualitative observations do not change model weights without out-of-sample evidence.

## Release readiness

The automated software pipeline is operational, while V1 remains the production baseline and V2 remains experimental pending leakage-safe out-of-sample validation. See [release readiness and remaining validation gates](docs/RELEASE_READINESS.md) and the [model validation status](docs/MODEL_VALIDATION_STATUS.md).

## Important limits
The original baseline formula is preserved as model v1. An experimental interaction model v2 is evaluated alongside it; v2 does not replace v1. The out-of-sample pipeline saves the first pregame projection for each game and grades it against later final scores. The live report shows the current V1 settled count and paired V2 count; both remain descriptive until at least 100 verified settled games are available for calibration review. Neither model is calibrated or a proven positive-EV system. Do not issue official bets until at least 100 settled games are available for calibration review, market freshness is confirmed, and relevant player availability is independently verified. The ESPN public injury endpoint is sparse; an empty feed is not confirmation that players are available. Missing inputs are reported, never guessed. The situational research dossier does not change V1/V2 projections; travel remains unknown until verified team/venue coordinates are available, and coaching/tactical research remains a source-backed manual-review task. Public split divergence is not proof of professional or large-wager activity.

### Wager tracker conventions
- The line is the handicap for the selected side: home -3.5 or away +3.5.
- line_convention defaults to selected_side. Use home_handicap only for legacy rows that store the home team's line regardless of selection.
- odds_format must be american or decimal; blank values default to American odds.
- Official recommendations, B-tier research, single user-placed wagers, and user-placed tickets remain separate.
- Multi-leg tickets are recorded in `tracker/user_placed_tickets.csv`; each ticket is graded once after every leg has a verified final score. Missing stake or combined ticket odds leaves profit and ROI unknown rather than fabricated.
- B-tier stakes count as zero unless placed_by_user is true.

## GitHub Actions secrets
Add these two free API keys as repository Actions secrets:
- HOOPSAPI_API_KEY — https://hoopsapi.com/sign-up
- PLAYBOOK_API_KEY — https://playbook-api.com (optional, for aggregate betting splits)

Never paste API keys into source files, commit history or chat. Add them at:
https://github.com/brodiebigin/ncaab-research-engine/settings/secrets/actions

## Automated schedule
The GitHub Actions research workflow runs at 12:00, 13:00, 17:30, and 21:30 UTC. The 12:00 UTC run provides an earlier morning report (6:00 AM Central during standard time); the odds cache is reused briefly so scheduled collection stays within the advertised free-tier request budget. Later runs refresh prices after the cache expires. Workflow runs and artifacts are available in the repository's Actions tab.

## Automated schedule
The GitHub Actions research workflow runs at 12:00, 13:00, 17:30, and 21:30 UTC. The 12:00 UTC run provides an earlier morning report (6:00 AM Central during standard time); the odds cache is reused briefly so scheduled collection stays within the advertised free-tier request budget. Later runs refresh prices after the cache expires. Workflow runs and artifacts are available in the repository's Actions tab.

## Run
    pip install -r requirements.txt
    python -m app.daily
    python -m unittest discover -s tests

Daily report: reports/generated/daily_report.md
Decision queue: reports/generated/decision_ledger.csv

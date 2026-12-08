# NCAAB Research Engine

Automated NCAA Division I men's basketball research pipeline.

## Free-tier data sources
- NCAA.com daily D-I men's scoreboard through the public NCAA API proxy.
- ESPN public men's college basketball scoreboard as an independent schedule/results cross-check; partial secondary feeds are not allowed to expand the canonical slate.
- Bart Torvik season ratings CSV: adjusted offense, adjusted defense, adjusted tempo and team ratings; no key required.
- Bart Torvik Four Factors and player advanced profiles: free public CSV exports; the player endpoint may return 403, so source availability is monitored.
- ESPN men's college basketball player and team box scores mirrored by [SportsDataverse hoopR-mbb-data](https://github.com/sportsdataverse/hoopR-mbb-data): public GitHub release asset, no API key, CC BY 4.0. The engine checks both player-box and team-box GitHub updated_at timestamps and rejects the fallback if either is older than 48 hours; source ages over 24 hours are explicitly marked stale and block confidence in an availability/profile match. Attribution: hoopR-mbb-data / SportsDataverse; upstream source ESPN. [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).
- HoopsAPI NCAA odds: primary provider; free tier advertises 10 requests/day; API key required.
- TheRundown NCAA odds: optional free-tier fallback when HoopsAPI has no fresh quotes; 20,000 data points/day and up to 200,000/month, five-minute-delayed pregame moneyline/spread/total from DraftKings, FanDuel and BetMGM; API key required. It is not a historical odds archive.
- The Odds API NCAA odds: optional secondary provider, intentionally disconnected from the free-only production workflow. Do not add `THE_ODDS_API_KEY` or enable secondary/alternate requests unless the user explicitly approves a verified no-cost quota.
- Optional alternate spreads/totals: implemented for research but hard-disabled in the free-only production workflow. Do not enable or supply a secondary-provider key without explicit user approval and confirmation that the usage is fully covered by a free quota.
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
- Two user-facing model tracks only: **V1 Production** (frozen reference baseline) and **V2 Challenger** (one consolidated shadow challenger). V2's internal interaction, Four-Factor, learned-residual, adaptive-alpha, venue, and calibration experiments are component candidates/diagnostics—not separate production models and not additive by default. Margin and total components are evaluated independently on matched chronological cohorts; no component enters production without later-holdout and prospective validation.
- Append-only `data/model_market_history.csv` preserves every V1/V2 market evaluation by game, book, market, side, line, price and capture timestamp; identical snapshots are deduplicated.
- `reports/generated/model_comparison.csv` records paired V1/V2 pregame score, margin and total projections for each eligible game, with the differences shown in the daily report.
- ESPN public injury endpoint output when available; its coverage is sparse and an empty feed is not confirmation of player availability.
- Tip-Off Status public RSS availability-change monitor for selected conferences; unofficial notes are labeled, source links/timestamps are retained, and alerts are not automatically applied to player projections.
- Aggregate ticket-share vs money-share divergence watch.
- Game-by-game investigative research dossier: NCAA season-to-date game logs, archived rest-day and tip-time results, current-season comparable-opponent style summaries, matched availability alerts, matchup efficiency context, and explicit unknowns for travel and tactical research.
- Free Bart Torvik Four Factors and shooting-profile context (offensive/defensive eFG%, turnover rate, rebounding, free-throw rate, and three-point attempt rate), kept descriptive and separate from V1 projections.
- Player-season profiles: Bart Torvik is primary when available; otherwise a fresh CC BY 4.0 ESPN/SportsDataverse player-box fallback supplies minutes share, a box-score-derived usage estimate using matched team-box totals, starts, recent minutes, and shooting/box-score context. Usage percentages with low sample or out-of-range values are withheld; per-40 possessions-used volume is retained separately. ESPN injury alerts are joined by exact athlete and team IDs; other alerts require exact normalized player and team identity. The ESPN fallback does not invent BPM/offensive rating, expected minutes, injury impact, or point adjustments.
- Per-game human analyst review intake: `reports/generated/analyst_review_queue.csv` contains one `NOT_REVIEWED` row for every scheduled game, with required thesis, countercase, availability/rotation, tactical, market/price, confidence, decision, and source/timestamp fields. Blank fields remain unknown; the queue is not a machine-generated handicap.
- Integrated research-first decision ledger: market-level research queue, independent-research status, price freshness checks, model/market disagreement flags, evidence blockers, and explicit separation between model-only authorization and human analyst decisions.
- Decision ledger separates hard execution/integrity gates (`decision_blockers`, `hard_gate_status`) from uncertainty/research warnings (`research_gaps`); a model-only PASS never closes the independent human handicap route.
- Featured and alternate-line probability scoring are archived and backtested separately; V1 Production is paired against the consolidated V2 Challenger and its internal component alternatives on identical game/market/line outcomes. Component-level comparisons belong in the technical validation appendix, not as additional user-facing model versions. Alternate outputs: `alternate_market_probability_results.csv`, `alternate_market_probability_summary.csv`, and `alternate_paired_market_comparison.csv`.
- Separate official, B-tier, user-placed, whale-signal and performance ledgers.
- `tracker/recommendation_events.csv` is an append-only event ledger for official picks, B-tier candidates, likely-winner selections, parlay legs, user placements, settlements and corrections. Each executable recommendation requires its exact book, odds, quote timestamp, market and side; conflicting event IDs are rejected. Parlay legs are candidate records, not separate placed tickets.
- `reports/generated/candidate_pool.csv` and the daily report now publish separate complete rankings for likely winners, parlay-leg candidates, straight-bet research candidates, underdogs, totals, first-half markets, and all market quotes. These are independent discovery lists: negative straight-bet EV does not remove a high-probability winner or parlay-leg candidate. Current probabilities are labeled uncalibrated; this layer does not claim parlay payout, correlation, or ticket EV.
- The human review queue is preserved across daily refreshes so analyst-entered thesis and decisions are not silently overwritten. Only rows with an explicit `final_decision` (`OFFICIAL`, `B_TIER`, `RESEARCH`, or `PASS`), a decision timestamp, and structured market/price provenance are published to the recommendation event ledger. Free-text leans and model-only candidate rows are never auto-promoted. Missing exact-price fields are reported for correction; they are not guessed.
- The daily human review queue now includes one editable row for each collected sportsbook market quote, in addition to game-level research intake. Candidate rows are keyed by a stable candidate ID, prefill exact market/period/side/line/book/odds/format/quote timestamp and model metadata, and preserve analyst decisions across refreshes. They remain `NOT_REVIEWED` until a human acts; only explicit timestamped decisions publish to the immutable ledger. This creates a traceable review path for likely winners and parlay legs without auto-promoting model output.
- Structured publication fields include `recommendation_purpose` (`likely_winner`, `straight_bet`, `parlay_leg`, `underdog`, `total`, `first_half`, `other`, etc.), exact `market`/`period`/`side`/`line`, `book`, `odds`, `odds_format`, and provider `quote_timestamp_utc`. The decision class determines the official/B-tier/research/pass bucket; parlay-leg candidates remain distinct from straight-bet recommendations.
- Automatic grading when final scores are supplied by the NCAA scoreboard.

## Integrated research and decision operation
The decision ledger is a research-prioritization layer, not the handicapper or final betting-card authority. V1 Production is the protected baseline and V2 Challenger is a shadow diagnostic—not veto authorities. A negative/weak model screen closes only that model candidate, never independent matchup review. Missing or stale prices prevent an executable price/EV claim, but do not remove a game from matchup research. Missing injury, venue, travel, or tactical evidence lowers confidence and remains visible; only genuine integrity failures (wrong game, started/cancelled event, unresolved market-side mapping) or a material unresolved player-availability issue should prevent a wager decision. The analyst must independently assess sides, totals, moneylines, first-half markets, and alternate prices, then verify the exact offered price. No uncalibrated model probability may be presented as validated EV. See research/research_first_handicap_policy.md, the evidence architecture, and the capability register.

## Qualitative handicapping standard
The daily engine's situational CSV is supporting evidence, not a completed qualitative handicap. Every matchup must still receive source-backed review of availability and player impact, travel/rest/local tip time, current-season comparable opponents, coaching/tactical interaction, venue/schedule context, and market behavior. Follow [the required qualitative research protocol](research/qualitative_research_protocol.md). Unknowns remain unknown; qualitative observations do not change model weights without out-of-sample evidence.

## Release readiness

The automated software pipeline is operational. The only user-facing model tracks are V1 Production and the consolidated V2 Challenger; V2 remains shadow-only pending leakage-safe out-of-sample and prospective validation. See [release readiness and remaining validation gates](docs/RELEASE_READINESS.md) and the [model validation status](docs/MODEL_VALIDATION_STATUS.md).

## Important limits
V1 Production remains the benchmark forecast and the consolidated V2 Challenger remains experimental. Neither model is calibrated or a proven positive-EV system; model probabilities and raw EV are screening evidence only, not proof of edge. This does not prohibit a human analyst from issuing an independently researched recommendation. A manual official recommendation may be made when the matchup thesis is independently supported, the exact current book/market/side/line/price is verified, material availability is resolved or explicitly treated as uncertainty, and the price remains playable. Record model disagreement and uncertainty rather than letting an uncalibrated model veto the handicap. Stale/missing odds block claims that a price is executable, not matchup research itself. An empty injury feed is not confirmation that players are available. Missing inputs are reported, never guessed. The situational dossier supports—but does not replace—source-backed human tactical review. Public split divergence is not proof of professional or large-wager activity.

### Wager tracker conventions
- The line is the handicap for the selected side: home -3.5 or away +3.5.
- line_convention defaults to selected_side. Use home_handicap only for legacy rows that store the home team's line regardless of selection.
- odds_format must be american or decimal; blank values default to American odds.
- Official recommendations, B-tier research, single user-placed wagers, and user-placed tickets remain separate.
- Multi-leg tickets are recorded in `tracker/user_placed_tickets.csv`; each ticket is graded once after every leg has a verified final score. Missing stake or combined ticket odds leaves profit and ROI unknown rather than fabricated.
- B-tier stakes count as zero unless placed_by_user is true.

## GitHub Actions secrets
Add these API keys as repository Actions secrets:
- `HOOPSAPI_API_KEY` — primary NCAA odds provider: https://hoopsapi.com/sign-up
- `THERUNDOWN_API_KEY` — optional free independent odds fallback: https://therundown.io/docs/quickstart
- `PLAYBOOK_API_KEY` — optional aggregate betting splits: https://playbook-api.com

Never paste API keys into source files, commit history or chat. Add them at:
https://github.com/brodiebigin/ncaab-research-engine/settings/secrets/actions

## Optional alternate-line collection
Alternate-line collection is implemented but hard-disabled in the free-only production workflow. Do not enable it or add a secondary-provider key unless the user explicitly approves after verifying a genuinely free quota. The ordinary daily workflow uses the primary HoopsAPI provider only for odds.

## Automated schedule
The GitHub Actions workflow runs at 12:00 UTC and hourly from 16:00 through 23:00 UTC, plus 00:00 UTC. The odds cache avoids unnecessary repeat requests between runs. The optional secondary odds provider is queried only when the primary has no usable slate quotes and no fresh secondary cache is available. Workflow runs and artifacts are available in the repository's Actions tab.

## Run
    pip install -r requirements.txt
    python -m app.daily
    python -m unittest discover -s tests

Daily report: reports/generated/daily_report.md
Decision queue: reports/generated/decision_ledger.csv


### Unique winner and parlay outcome rankings
The full candidate archive retains every distinct book/price/timestamp quote. The likely-winner, parlay-leg, and underdog rankings collapse multiple sportsbook quotes for the same game/model/market/period/side into one outcome, selecting the best valid decimal payout across American and decimal price formats. This prevents one team from appearing repeatedly because multiple books quoted the same outcome. The selected book, exact price, format, and timestamp remain attached to the ranked outcome. The ranking also compares the selected quote timestamp with timestamps available for the same outcome and flags when the best payout is older than a newer quote. This is only a relative comparison within the collected candidate pool—not proof that any quote is current, executable, or available now, and not an authorization to bet.

### Parlay evaluation
`app/parlay_analysis.py` calculates combined decimal/American payout, one-unit return, break-even joint probability, and estimated ticket EV when a joint probability basis is available. For distinct games it may show the product of leg probabilities, but labels this strictly as an independence-assumption estimate—not calibrated joint probability or a betting edge. Same-game or unknown-game combinations do not receive a multiplied probability or EV unless an explicit joint probability is supplied. The supplied value is retained as an input, not independently validated. This module does not generate or authorize parlays.


### Recommendation-level performance audit
The daily run also builds `reports/generated/recommendation_performance.csv` and `recommendation_performance_detail.csv` from the append-only event ledger. Each `recommendation_id` is counted once using its latest recorded recommendation snapshot; subsequent settlements, corrections and withdrawals are applied chronologically. Summaries separate purpose (likely winner, parlay leg, straight bet, underdog, total, first half) from bucket (official, B-tier, research, etc.). Win rate is reported separately from profitability. ROI is only calculated when every settled recommendation in that group has an explicitly recorded stake and net profit; missing values are never estimated. User-placed tickets remain a separate ticket-level record and are not multiplied by counting each parlay leg as a wager.


Recommendation-ledger settlements are appended automatically from verified final scores during the normal settlement pass. Only full-game recommendation records are settled; first-half research rows and parlay-leg candidate records are not treated as separate placed wagers. Repeated runs are idempotent for the same recommendation snapshot and score. A changed final score creates a new immutable settlement event rather than rewriting history. Net profit is recorded only when stake and exact odds are present and valid.


## Independent-first dual-track betting workflow

Use [docs/INDEPENDENT_FIRST_DUAL_TRACK_WORKFLOW.md](docs/INDEPENDENT_FIRST_DUAL_TRACK_WORKFLOW.md) for daily comparisons between the original independent handicap (Track A) and the model research track (Track B: V1 Production plus the consolidated V2 Challenger). Internal V2 component experiments are inspected only after Track A has been timestamp-locked. The order is mandatory: complete and timestamp-lock the original prompt's full-slate independent handicap in a separate context **before** opening model rankings, candidate pools, projections, or recommendation reports. Only then retrieve the newest completed production artifact and perform the reconciliation. The original user prompt remains unchanged; this document defines only the isolation and comparison procedure. If model outputs have already been viewed in the independent context, disclose that the blind requirement was compromised and rerun Track A cleanly. The pipeline's analyst review queue is intake, not an independently completed handicap; blank/NOT_REVIEWED rows must never be presented as Track A results.

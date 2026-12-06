# Daily NCAA Official-Card Runbook

## Purpose

Use this procedure to generate the current full-slate research package and evaluate the strongest independently researched matchup theses and compare them with V1/V2 and available market prices. This is a decision-support workflow, not an automatic betting authorization.

## Run the pipeline

1. Open **Actions → Daily NCAAB Research** in this repository.
2. Select **Run workflow**, choose the `main` branch, and confirm.
3. Wait for the `research` job to complete. The job runs unit tests, generates the daily research package, publishes the report artifact, and commits data snapshots/report outputs.
4. Open the completed run and download the `ncaab-daily-research-report` artifact, or inspect `reports/generated/daily_report.md` on main.

A main-branch code push whose commit message contains `[daily-run]` also executes the full collection/generation path. Ordinary code pushes run tests only.

## Required outputs to inspect

- `reports/generated/daily_report.md`: full schedule, data health, market coverage/freshness, research and decision summary.
- `reports/generated/analyst_review_queue.csv`: one row for every scheduled game; explicitly blank fields for the human matchup thesis, strongest countercase, availability/rotation impact, tactical matchup, invalidation conditions, exact executable price, playable limit, confidence, final decision, and source URLs/timestamps. Blank means not reviewed, never neutral.
- `reports/generated/decision_ledger.csv`: market-level research queue including V1/V2 market evaluations, quoted book/line/odds, provider capture time, quote age, model screen, independent-research status, quality checks, blockers, and authorization flag.
- `reports/generated/daily_report.md` → Alternate spread and total market evaluations: exact alternate lines retrieved for a bounded shortlist when enabled; separate alternate probability diagnostics and V1/V2 paired comparisons are published alongside the featured-market scorecard.
- `reports/generated/alternate_market_probability_results.csv`, `alternate_market_probability_summary.csv`, and `alternate_paired_market_comparison.csv`: alternate-line backtests kept separate from main-line calibration and V1/V2 comparison.
- `reports/experimental/*_v1_v2_shadow_predictions.csv`: separate V2 shadow predictions; never merge these into the V1 official card.
- `tracker/official_picks.csv`: persistent official-pick tracking. Only record a wager as official after it is explicitly approved and its exact book, line, odds, timestamp, and stake are captured.

## Official-card release rules

- V1 is the production projection baseline. V2 and diagnostic overlays remain shadow/evaluation-only until prospective evidence supports promotion.
- Treat a price as actionable only when its sportsbook/provider capture timestamp is present, its quote is no more than 45 minutes old at decision time, and the exact market/side/line is corroborated by market-quality checks.
- Missing or empty injury feeds mean availability is unknown, not that all players are healthy.
- A raw model EV screen is not a calibrated betting edge and cannot authorize an automated model wager. It also cannot veto an independent human handicap. For a human official recommendation, verify the matchup and exact executable price, research material player/rotation uncertainty, document the tactical/matchup thesis and strongest opposing case, and adjust confidence/price limits for unresolved non-critical context. Missing or stale prices require repricing, not deletion of the matchup from research.
- Missing schedule, venue, market, or projection coverage must be called out; never silently drop a game.
- A model-screen failure alone is not a final game pass. A human official recommendation may proceed only after an independently supported matchup thesis, strongest opposing case, material availability review, exact market mapping, and current executable price are documented. Keep B-tier/watchlist separate and track them at 0 official units unless the user confirms a placed wager.

## Current release status — December 4, 2026

- Pipeline generation and CI are operational; the December 4 full run #1622 succeeded.
- V1 remains the production baseline; V2 remains shadow-only.
- The current strict timestamped archive has 24 settled V1 observations and 22 paired V2 observations. This is insufficient for robust probability calibration or model selection.
- No qualifying same-book near-close pre-tip CLV sample is established.
- Player-minute forecasts and player-box ingestion are descriptive/exploratory; they do not establish timestamped availability or validated player-impact adjustments.
- Therefore the pipeline is ready to generate the research package, but the current evidence does **not** support automatic model-generated wager authorization. A `PASS_MODEL_SCREEN` is only a model result, not a final matchup pass; independent human research remains open. A human official recommendation still requires a supported thesis, opposing-case review, material availability assessment, and an exact current executable price.

## Postgame

Grade official recommendations separately from B-tier research and user-placed wagers. Preserve the pregame price and timestamp, final result, closing price where available, CLV, units, and reason for any override. Never backfill a pregame quote or claim CLV without a timestamped source record.


Manual Actions dispatch runs unit tests only by default. Set the `run_daily` input to true to run the full data-collection pipeline and publish reports; this consumes provider quota.


## Human handicap completion (required)

The generated `analyst_review_queue.csv` is the explicit per-game checklist. Complete it using `research/qualitative_research_protocol.md` before deciding the official card. The automated pipeline cannot perform or certify live tactical/beat-reporter research on its own. For each official candidate, retain primary-source URLs and timestamps, the strongest opposing case, the exact currently offered book/line/odds, a maximum playable price, and invalidation conditions. An empty review field means not reviewed. No pick count target exists; PASS is valid.

## Dual-track model-versus-independent handicap (required for pick review)

After the latest completed run, download the full `ncaab-daily-research-report` artifact. Use the reusable prompt in [DUAL_TRACK_INDEPENDENT_VS_GITHUB_BETTING_PROMPT.md](DUAL_TRACK_INDEPENDENT_VS_GITHUB_BETTING_PROMPT.md) together with `daily_report.md`, `candidate_pool.csv`, `decision_ledger.csv`, `investigative_research.csv`, and model/market diagnostics where available.

The review must produce two cards **separately** before comparison:
1. GitHub model picks copied faithfully from its candidate rankings and decision outputs. Keep V1 production baseline distinct from V2/shadow outputs. Preserve raw probabilities/EV and their uncalibrated caveats.
2. Independent original-prompt picks, handicapped blind to the GitHub selections using full-slate research, current matchup evidence, injuries/rotations, tactical context, market prices and counterarguments.

Then compare every pick from both sources. For each GitHub model pick, explicitly say whether independent analysis agrees, partially agrees, disagrees, or has no opinion. Also identify independent-only picks the GitHub model missed. Match exact market/period/side/line; same-team picks at different lines are directional, not exact agreement. Explain each disagreement and identify whether it is driven by model assumptions, market price, matchup facts, availability, data gaps or line mapping.

Do not present the model's raw probability as calibrated, model raw EV as proven edge, or a short-priced winner as a straight-bet value selection. Keep likely winners/parlay legs separate from straight bets; do not remove them solely for poor straight-bet EV. A model/analyst agreement does not create statistical independence or justify increasing stake. Final card can be empty; B-tier candidates remain separate and 0u unless user confirms placement.

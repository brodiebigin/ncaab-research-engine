# V2/V3 unified execution plan and new-chat handoff

Last verified: 2026-12-07
Repository: `brodiebigin/ncaab-research-engine`
Production baseline: V1 (protected)
Spending constraint: $0 incremental spend; use existing free sources, quotas, GitHub Actions and archived data only.

## Objective

Improve the quality of actual NCAA Division I men's basketball betting selections across moneyline, spreads, full-game totals, team totals and (when results/quotes are reliable) first-half markets. The target aspiration is 80% winning selections, but it is not a claim, guarantee, or reason to cherry-pick. Optimize the actual decision process at executable prices, not outright winner accuracy alone. Avoid -5000 moneyline selections being counted as useful picks simply because they are likely to win.

## Current verified state

- Production workflow #2276 (run ID 47915472556) completed successfully on Dec. 7, including Python 3.11 and 3.12 full quality gates, production data collection/report generation, artifact publication and commit of snapshots/reports.
- V1 remains the protected production baseline.
- V2 remains experimental/shadow-only. The latest identical-game V1/V2/market comparison: 135 games over 3 dates; V1 91/135 (67.41%), Four-Factor V2 91/135 (67.41%), market favorite 98/135 (72.59%). V2 has not beaten V1 on winner accuracy or the market in this paired cohort.
- The paired V1/V2 margin/total error intervals previously observed cross zero. V2 has shown some margin-error improvement in the strict ratings replay, but total error has not consistently improved. Test the components independently.
- V3's neutral-site total adjustment currently has zero confirmed neutral-site observations in its dedicated summary; it has no validated result yet. Do not call it a proven model.
- Latest selection backtest covers only 3 evaluation dates and is explicitly insufficient: overall V1 top-5 7/11 (63.64%, +2.565u), top-10 9/21 (42.86%, -3.655u), top-20 19/41 (46.34%, -5.218u). These figures are exploratory only, not reliable estimates. Some market-specific slices look stronger or weaker, but all fail the minimum 100 bets / 10 dates gate.
- Full-game market archive coverage in the latest coverage audit: 203/255 schedule events (79.61%) for moneyline/spread/game total; H1 moneyline 201/255 (78.82%), H1 spread/total 203/255 (79.61%); H2 moneyline 198/255 (77.65%), H2 spread/team totals 90/255 (35.29%), H2 totals 168/255 (65.88%). These are all-schedule denominators, not D-I-only coverage. Every reported archive quote passed the strict pre-tip timestamp check; preserve provider-vs-engine timestamp provenance.
- Current probability estimates include fixed heuristic distribution scales and are not adequately calibrated. The first walk-forward moneyline overlay worsened scores on its single target date; do not deploy it.
- The official recommendation ledger is not yet a complete record of the analyst workflow. User-reported 4-14 results cannot be reconstructed from the committed official-pick CSV because that ledger is empty. Do not silently merge user tickets, model candidates, official recommendations, or B-tier leans.

## Workstream A — selection/backtest integrity

1. Reconcile every candidate against settled schedule results using stable game IDs and validated fallback matching. Report unmatched, ambiguous, mismatched, postponed and non-D-I events explicitly.
2. Require exact pregame line, price, book, source timestamp and period. Select the most widely quoted exact line, then the best executable price at that line. Exclude stale/post-tip quotes.
3. Simulate Top 5/10/20 and 70/75/80% thresholds independently by market and decimal price band. Also evaluate rank-based selections without arbitrary probability cutoffs. One selection per game per pool; account for pushes, vig, price limits and missing availability.
4. Add date-block walk-forward selection: choose thresholds/rules only from earlier dates, apply unchanged to later holdout dates. Do not tune and score on the same dates. Keep the 100-bet / 10-date interpretation gate; show insufficient samples honestly.
5. Keep ML, ATS, totals, team totals, H1 and H2 separate. Report wins/losses/pushes, hit rate, flat-stake ROI, odds distribution, CLV, Brier/log loss where meaningful, confidence intervals and coverage.
6. Distinguish market-only baselines from model-driven selections. Backfilled odds do not create historical model predictions.

## Workstream B — V2 component experiments

Keep each model version immutable and timestamped. Compare on identical settled games:
- V1 reference.
- V2 interaction baseline.
- V2 Four-Factor model.
- V2 margin-only component.
- V1 total + V2 margin hybrid.
- V1 margin + V2 total hybrid.
- Four-Factor on/off ablation.
- Home-court and neutral-site adjustments separately.

For each, report margin MAE/bias/RMSE and winner direction; total MAE/bias/RMSE; market-specific probability Brier/log loss/calibration; and, only with exact historical prices, ATS/total/ML ROI and CLV. Bootstrap paired game deltas and date-block deltas. A component is not accepted just because it improves one point estimate or one metric.

## Workstream C — V3 venue and matchup validation

1. Build a confirmed venue/neutral-site audit from schedule source fields, with explicit unknown status; never infer neutral from tournament branding alone.
2. Record home, away, neutral, tournament and site-distance context as of pregame. Preserve source and capture timestamps.
3. Isolate V3 margin adjustment from total adjustment. Neutral-site total correction should not be allowed to change projected margin unless explicitly intended and tested.
4. Validate against V1 on identical confirmed neutral-site games and separately on ordinary home games. Report sample sizes and confidence intervals; if no confirmed games, report no result.
5. Add tests for ambiguous venue, missing venue, neutral tournament games, home-site tournament games and time-zone boundaries.

## Workstream D — calibrated probability and recommendation ledger

1. Treat current normal/logistic scales as screening heuristics, not validated probabilities.
2. Fit market-specific calibration only on prior dates, then score on later dates; keep ML, spread, totals, team totals and periods separate. Compare raw model, calibrated model and no-vig market on identical games.
3. Never apply a calibration map until there is enough prior history (currently 100 observations per model/market/period group) and meaningful later holdout volume. Track Brier, log loss, calibration-in-large, slope/intercept and reliability bins.
4. Create an append-only recommendation event log for every surfaced official pick, B-tier pick, pass and correction: game ID, date/tip, market, side, line, odds, book, quote time, source, model version, model probability, price-implied/no-vig probability, thesis, countercase, confidence, bucket, units, and whether user placed it. Never rewrite a pick after tip; corrections are new events.
5. Maintain separate official, B-tier, model-only and user-placed ledgers. User B-tier picks remain 0u unless user confirms placement. Grade at the exact recommended line and price, not a retrospectively improved number.

## Integrated delivery and release gates

Work in one coordinated development branch/PR series, but keep production V1 protected. Each PR must include regression tests and a clear report schema. Run complete Python 3.11 and 3.12 tests. Run production collection only through the existing free workflow and quotas.

A release candidate must:
- Pass full tests and data-integrity audits.
- Show no post-tip leakage and explicit coverage/matching diagnostics.
- Beat V1 and the no-vig market on relevant identical-game out-of-sample metrics, with date-block uncertainty supporting the result.
- Demonstrate positive, stable ROI after vig at executable prices before any betting-edge claim.
- Meet the minimum sample gate (at least 100 bets over at least 10 evaluation dates for strategy interpretation; larger samples preferred).
- Preserve separate market results and show a reasonable number of selections; no forced 80% threshold and no hidden exclusions.

Until then: V1 remains benchmark, V2/V3 remain shadow research, and no experimental version independently authorizes an official wager.

## New-chat continuation prompt

Continue the NCAA men's basketball model research in GitHub repository `brodiebigin/ncaab-research-engine`. Read this handoff and the latest `docs/MODEL_VALIDATION_STATUS.md`, inspect current main/PRs/Actions and generated reports before making changes. Continue implementing the integrated V2 component/hybrid experiments, V3 venue validation, chronological market-specific selection backtests, calibration, data coverage audits and append-only recommendation ledger. Preserve V1 unchanged. Use only free resources ($0 incremental spend); do not ask for paid API keys or enable paid historical odds. Do not claim an 80% win rate without adequate chronological evidence. Make actual code/test/PR progress, run Python 3.11/3.12 tests, and report exact commits, PRs, run IDs, sample sizes and blockers. Do not merely repeat a roadmap.

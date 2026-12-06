# December 6, 2026 — Pick Quality Failure Audit

## Scope and release posture

This audit is based on the repository's December 6 production report and source code. It does not claim that a model or betting strategy is profitable. The current production run is a successful software run, not evidence of betting edge.

A remediation branch is being used so that experimental changes do not silently replace the main-branch benchmark.

## Findings

### 1. The 4–14 recommendation record is not present in the repository

- `tracker/official_picks.csv` contains only its header.
- `tracker/performance.csv` contains only its header.
- The generated performance report currently reports one B-tier win and one B-tier loss, plus four user-placed ticket outcomes (one win, three losses) without stake/odds sufficient to calculate net units.
- Therefore, the stated 4–14 record cannot be independently reconstructed or attributed to V1, V2, an analyst card, or user-placed bets from the committed tracker.
- Do not use the 4–14 number as a model-training target until every wager is logged with its original pregame timestamp, market, side, line, odds, source, recommendation bucket, and placement status.

### 2. The current probability layer is a heuristic, not a fitted probability model

In `models/projection.py`, `grade_market_rows` uses fixed normal-distribution assumptions:
- Full-game spread standard deviation: 11.5 points.
- First-half spread standard deviation: 8.2 points.
- Full-game total standard deviation: 14.5 points.
- First-half total standard deviation: 10.5 points.
- Team-total standard deviations: 9.8 full game and 7.0 first half.
- Moneyline probability uses a fixed logistic scale of 8.8 margin points.

These parameters are not currently calibrated by market, season phase, favorite/dog size, total range, or first-half/full-game segment. Consequently, raw edge and EV are screening heuristics only. They must not be presented as validated probabilities or profitable signals.

### 3. Current walk-forward calibration has not produced a usable overlay

The December 6 `walk_forward_calibration_summary.csv` reports zero calibrated observations across all listed model/market groups. The required 100 prior observations have not been met in the correct chronological training groups. This is a valid safety result, but it means the probability layer remains uncalibrated.

### 4. V2's improvements are market-specific and not sufficient for promotion

December 6 results:
- V1: 138 settled pregame games; winner accuracy 63.04%; margin MAE 9.723; total MAE 12.789.
- Latest Four-Factor V2: 113 games; winner accuracy 66.37%; margin MAE 9.564; total MAE 13.453.
- On paired full-game market probabilities, V2 has lower Brier score for moneyline (0.200639 vs 0.212299) and spread (0.249324 vs 0.266083), but worse for away team total (0.286367 vs 0.273015), home team total (0.258611 vs 0.267211 is slightly better), and full-game total (0.287150 vs 0.273773).
- These are small, evolving samples and are explicitly marked insufficient/evaluation-only. They do not establish ATS, totals, ROI, or positive expected value.

The timestamped ratings replay has 119 paired games. V2 margin MAE is 9.513 vs V1 9.861 (0.348 points better), while V2 total MAE is 13.859 vs V1 13.424 (0.435 points worse). This supports testing margin and total components separately; it does not justify a blanket V2 promotion.

### 5. V1 and V2 treat home-court advantage differently

V1 adds the full 2.5-point home-court adjustment to the home score, increasing both projected margin and projected game total by 2.5. V2 splits the home-court adjustment across home and away scores, changing margin without changing the sum. This is a material model-definition difference and must be isolated in paired testing. Do not overwrite historical V1 rows or silently relabel the changed formula as V1.

### 6. Closing-line evidence is not yet sufficient to validate betting edge

The CLV summary labels all current groups insufficient-sample and does not verify true close-window coverage. Some rows are based on cross-book medians or observed snapshots rather than a verified same-book close. Report snapshot movement and true closing-line value separately; do not infer ROI from either.

### 7. The official recommendation ledger is disconnected from the human recommendation workflow

The automated decision ledger explicitly marks every row as not eligible for an automated model card and requires human review. That is safer than automatic wagering, but the repository currently has no complete, append-only record of every assistant-issued official recommendation, secondary pick, pass, and user-placed ticket. Without this bridge, the system cannot learn whether the actual recommendation process is improving.

## Required remediation sequence

1. **Recommendation audit trail:** create a durable append-only record for every surfaced recommendation and pass. Freeze game ID, date/tip, market, side, line, odds, book, quote timestamp, model versions, model probabilities, independent thesis, countercase, confidence, bucket, units, and whether the user placed it. Never overwrite a pick after tip; corrections must be new audit events.
2. **Separate evaluation targets:** report winner accuracy, ATS, totals, moneyline, first-half markets, ROI, CLV, Brier score, log loss, calibration, and forecast error separately. Keep official, B-tier, model-only, and user-placed results distinct.
3. **Fix probability estimation:** replace fixed unvalidated spread/total/moneyline scales only after chronological, market-specific training and held-out evaluation. Use date-grouped walk-forward splits, minimum sample gates, shrinkage, calibration diagnostics, and confidence intervals. Do not tune on the same games used for reporting.
4. **Component-level model experiments:** preserve V1 unchanged. Test margin and total components independently, including a hybrid that takes V2's margin forecast and V1's total forecast. Assign every experiment a unique version and immutable first-pregame snapshot.
5. **Selection backtest:** simulate the actual candidate filters and price limits at the exact recorded price. Include vig, pushes, price availability, stale quote exclusions, market/period, confidence bucket, and multiple-testing controls. Compare to market baselines and simple reference strategies.
6. **Promotion gate:** no model or filter becomes production because it improves winner accuracy alone. Require a predeclared minimum sample, positive and stable out-of-sample ROI after vig, non-negative/competitive CLV, calibration improvement where probabilities are used, and performance across chronological slices. If evidence is weak, retain shadow-only status.
7. **Daily release report:** prominently show the current official card (including an explicit no-bet result), recent and cumulative records by bucket, sample sizes, exact price limits, stale/missing-data blockers, and a clear distinction between successful software execution and validated betting performance.

## Non-negotiable safeguards

- No backfilling missing historical odds, closing lines, or pick timestamps.
- No using post-tip information in a pregame feature or projection.
- No changing old recommendations after results are known.
- No treating ticket-share/money-share divergence as verified sharp or professional action.
- No treating model/consensus agreement as independent confirmation.
- No increasing pick volume or stakes to recover losses.
- Keep V1 production and all experimental versions separately identifiable until a documented promotion decision is met.

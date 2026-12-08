# Model Validation Status

Last updated: 2026-12-04

## Production baseline

- V1 remains the protected production baseline.
- V2 remains shadow/diagnostic only. It is not authorized to replace V1 or independently authorize official wagers.
- Every model change must be evaluated against the same settled pregame games and must preserve source timestamps and game-level provenance.

## Historical results currently available

The repository's out-of-sample projection history currently contains a very small sample:

| Measure | V1 | Earlier V2 interaction model |
|---|---:|---:|
| Settled games | 24 | 22 paired |
| Outright winner accuracy | 12/24 (50.0%) | 11/22 (50.0%) |
| Margin MAE | 9.840 (24 games) | 9.816 (22 games) |
| Total MAE | 9.769 (24 games) | 11.245 (22 games) |

On the **same 22 paired games**, V2 minus V1 MAE was +0.003 points for margin and +0.946 points for totals. Thus the earlier V2 showed no meaningful margin improvement and worse total prediction error. The current ESPN Four Factors V2 version has **zero settled games** and therefore has no defensible win rate, ATS rate, totals rate, or profitability estimate yet.

These samples are diagnostic only. They do not establish long-run accuracy or positive expected value.

## Current V2 Four Factors feature path

- Bart Torvik remains preferred when its feed is fresh and valid.
- ESPN/SportsDataverse team-game box scores are the validated fallback.
- Only completed, paired games with reciprocal opponent scores and verified winner flags are eligible.
- Features are filtered to the validated D-I ratings universe and require at least two prior games per team.
- eFG%, turnover rate, offensive/defensive rebounding rates, and free-throw rate are calculated from underlying box-score counts.
- Early-season adjustments are shrunk according to the smaller paired team sample and remain capped.
- EST/EDT source timestamps are converted to UTC; feature snapshots must be strictly before game tip.
- Team-name matching currently covers 363 of 365 rated teams (99.5%) in the latest audited source.

The Four Factors coefficients are transparent research priors, not weights learned from a sufficiently large walk-forward sample. This version must remain experimental until its own settled results demonstrate improvement.

## Betting and release gates

- Same-day sportsbook prices must meet the 45-minute freshness gate. Older data may be retained for research but cannot authorize an official wager.
- Probability calibration requires at least 100 settled observations before calibration claims or weight promotion.
- Segment-level diagnostics require at least 30 observations per segment for interpretation.
- Source failures, missing players, unresolved team identity, stale prices, and incomplete qualitative research must block official-card authorization rather than silently default to neutral.
- V1 and V2 results, assistant recommendations, and user-placed tickets must remain separate in performance tracking.

## Leakage-safe history collection and backtest eligibility

- The daily pipeline now appends validated adjusted-efficiency rating snapshots to `data/ratings_history.csv`, retaining the source observation timestamp, season, and normalized team identity.
- Cached ratings retain their original fetch timestamp; a cache read is not relabeled as a fresh observation.
- The as-of selector returns only the latest team snapshot strictly earlier than the scheduled tip and within the requested season.
- Backtest scoring excludes projections that are explicitly marked ineligible or whose V1 projection timestamp is missing, invalid, or at/after scheduled tip when schedule date and tip-time metadata are available.
- Each V2 model version is checked against its own capture timestamp; a valid V1 timestamp cannot make a late V2 projection eligible.
- The CI regression suite covers append-only/idempotent archive behavior, timestamp and season isolation, post-tip exclusion, explicit ineligibility, and late V2 invalidation.
- Historical rows without sufficient timestamp provenance must not be treated as verified pregame evidence. Do not reconstruct old adjusted ratings from current-season ratings.

This infrastructure begins collecting valid future training/evaluation data. It does **not** retroactively create a full-season historical ratings archive, and it does not yet establish a new V1/V2 performance result.

## As-of ratings replay evaluator

- The daily pipeline now writes a separate `ratings_history_backtest.csv` and summary.
- For every settled schedule row, it selects each team's latest same-season adjusted-efficiency snapshot strictly before the listed Eastern tip, reconstructs the V1 projection, and records both snapshot timestamps.
- Games without both eligible snapshots, with invalid tip metadata, or without positive final scores are not scored.
- This is a forward-only replay beginning when the timestamped archive started. It cannot produce a full-season historical backtest from today's ratings.
- The replay is diagnostic only; it does not tune coefficients, change production projections, or authorize wagers.
- V1 and V2 are scored on identical eligible games; the summary reports paired MAE deltas and counts of games where V2's absolute error is lower.
- The complete-Four-Factors subset also reports V1 and V2 MAE on that same subset, isolating the incremental Four Factors contribution from the interaction-only fallback.
- Feature-history team joins use the same canonical NCAA aliases as the projection model, with regression tests for provider/schedule name differences and duplicate aliases.

## Replay coverage interpretation (Dec. 4, 2026)

- The initial replay evaluated 1,811 settled schedule rows, all of which predated the first archived ratings snapshot at 2026-12-04 15:31 UTC. None can be reconstructed without future-data leakage.
- The evaluator now reports these as `games_before_archive_start`, separately from genuine `missing_snapshots`, and records `archive_start_utc`.
- Eastern tip parsing is regression-tested, including the 6:00 PM ET to 23:00 UTC conversion.
- A usable settled-game sample can only begin after timestamped snapshots have been captured before tip on subsequent dates. Historical games will not be backfilled using current ratings.

## Paired V1/V2 walk-forward replay (Dec. 4, 2026)

- The strict archive replay now reconstructs V1 and V2 for the same settled games, using each team's latest adjusted-ratings snapshot and Four Factors snapshot strictly before the listed Eastern tip.
- The output records both models' projected margin/total and absolute errors, the V2 model/factor status, and the exact ratings and feature timestamps used.
- V2 interaction-only fallback games are distinguished from games where complete Four Factors were available; Four-Factor-only MAE is reported separately.
- The paired summary reports V2-minus-V1 MAE deltas and counts of games where V2's absolute error is lower. The complete-Four-Factors subset reports both V1 and V2 MAE on the same games, separating feature contribution from sample composition.
- Feature-history team joins use the projection model's canonical NCAA aliases, with regression coverage for provider/schedule name differences and duplicate aliases.
- The daily Markdown report surfaces the strict as-of replay summary; the CSV remains the detailed game-level audit.
- The evaluator is diagnostic and does not fit parameters or authorize picks. Samples remain insufficient until a meaningful number of post-archive games settle.
- The first archive run cannot score the 1,811 already-settled schedule rows because all predate the initial ratings snapshot. The next valid observations must come from games with archived pre-tip inputs.

## Promotion rule

Do not promote V2 because it has more features, a better-looking projection, or a short run of wins. Promote only after a paired, leakage-safe, walk-forward evaluation shows a repeatable improvement in the relevant margin, total, probability-calibration, and market-betting metrics. If evidence is insufficient, keep V1 as baseline and V2 in shadow mode.


## December 7, 2026 — validation and reporting expansion

- PR #158 merged the timestamp-strict pregame market-history coverage audit. The daily pipeline now writes `market_history_coverage.csv`, including per-market/period unique-game coverage, strictly pre-tip rows, post-tip and missing-timestamp exclusions, capture lead-time distribution, and paired same-book moneyline coverage. Unidentified/blank sportsbook names are excluded from paired-book counts.
- Production workflow #2276 completed successfully on Dec. 7, 2026, including both Python 3.11/3.12 quality gates and the production data-collection/report job. It published the `ncaab-daily-research-report` artifact. The refreshed `market_history_coverage.csv` reports 203/255 schedule games with full-game pregame snapshots (79.61%); H1 203/255 (79.61%); H2 90/255 (35.29%) for spread/team totals and 168/255 (65.88%) for game totals. These are all-schedule coverage figures, not D-I-only coverage.
- Added `chronological_winner_confidence_bands.csv` to the daily pipeline. It reports monthly and expanding-to-date winner accuracy in absolute projected-margin bands, with Wilson 95% intervals and explicit minimum-sample status. This is a diagnostic based on margin magnitude, not calibrated win probabilities. It must not be described as a true probability confidence band.
- The latest paired V1/V2/market comparison reports 135 identical settled games across only three evaluation dates: V1 91/135 (67.41%), Four-Factor V2 91/135 (67.41%), and market favorite 98/135 (72.59%). V2-minus-V1 accuracy difference is 0.00 percentage points (game-bootstrap 95% CI -4.44 to +4.44; date-block CI -5.88 to +2.25). The market favorite leads both by 5.19 points on this small cohort. This is winner-direction evaluation, not betting ROI.
- V1 remains production baseline. V2/V3 remain experimental. Do not interpret a 100% small-band result or a point estimate above V1 as evidence of an 80% repeatable winner rate.
- Next validation gates: run the complete CI suite against the new chronological diagnostic; generate the daily market coverage artifact; audit raw snapshot provenance and per-game capture depth; produce a materially larger identical-game V1/V2/market favorite comparison; and evaluate moneyline calibration on strictly later dates than the calibration training window. No probability overlay is promoted until its walk-forward Brier and log-loss improvements are stable against both raw V1 and the no-vig market benchmark.


## December 7, 2026 — raw market archive and moneyline calibration audit

### Pregame snapshot archive

- The persisted `data/odds_history.csv` contains 23,532 quote rows across five Eastern event dates (Dec. 3-7), 204 provider game IDs, and 203 normalized schedule-event keys.
- Every row has an effective pregame timestamp strictly before tip. 23,520 rows use provider `captured_at`; 12 rows use `observed_at` fallback because the provider timestamp is absent. There are no post-tip or wholly untimestamped rows in this archive.
- Full-game moneyline history contains 2,756 rows across 203 normalized events and 1,303 paired same-book/game quote sets. Latest home/away quote timestamps are synchronized in this archive (median, p90, and maximum skew are all zero minutes).
- Median full-game moneyline capture depth is seven distinct provider capture times per game (maximum 14).
- The schedule-level comparison now uses normalized, unordered home/away event keys and Eastern event date. After the Dec. 7 alias reconciliation, 203 of 246 schedule events in the archive's date range have a full-game moneyline snapshot (82.52%); no market event remains unmatched to the schedule. The denominator includes non-D-I opponents. Eight missing-snapshot games have already been explicitly classified as non-NCAA-D-I; other opponent classifications remain to be audited, so 82.52% is an all-schedule coverage figure, not a D-I-only rate.
- H1 moneyline coverage is 201/246 (81.71%); H2 moneyline coverage is 198/246 (80.49%). H2 spread and team-total coverage is materially thinner at 89/246 (36.18%), and H2 total coverage is 168/246 (68.29%). Do not assume H2 market availability is comparable to full-game coverage.
- The schedule-level coverage report now exposes both archive-internal coverage and the schedule denominator, plus unmatched schedule and market events. The audit also distinguishes provider timestamps from engine-observation fallback timestamps.

### Moneyline model versus no-vig market

Using the persisted `backtest_probability_results.csv` model probabilities, raw pregame odds snapshots, settled schedule results, same-book paired quotes, and canonical home/away orientation, the V1, Four-Factor V2, and no-vig market share an identical 122-game cohort across Dec. 4-6. These are archived pregame probabilities, not retrospective projections.

| Forecast | Games | Brier | Log loss | Winner accuracy |
|---|---:|---:|---:|---:|
| V1 | 122 | 0.202806 | 0.592345 | 68.03% |
| Four-Factor V2 | 122 | 0.198776 | 0.581931 | 68.03% |
| No-vig market | 122 | 0.183196 | 0.541356 | 72.13% |

- V1-minus-market Brier difference is +0.019610 (paired game-bootstrap 95% interval +0.000889 to +0.036595); log-loss difference is +0.050989 (95% interval +0.005160 to +0.093127). V1 is worse than the no-vig market on both proper scoring rules in this cohort.
- Four-Factor V2-minus-market Brier difference is +0.015580 (95% interval -0.001115 to +0.031670); log-loss difference is +0.040575 (95% interval -0.002750 to +0.081713). Both intervals cross zero. V2 has not demonstrated a reliable improvement over the market.
- V2-minus-V1 Brier and log-loss intervals also cross zero. The models have identical winner accuracy on this cohort, while the no-vig market is higher by 4.10 percentage points.
- Probability calibration bias (mean model probability minus observed home-win rate) is -8.60 points for V1, -8.12 for V2, and -6.17 for the market. Both models understate the realized home-win rate more than the market in this cohort.
- This is an independent reconstruction from committed model probability results and raw market snapshots. The new `moneyline_market_calibration_comparison.csv` will publish the same-game scores and paired intervals in the daily report after the next production run; no probability overlay is applied.

### First strictly walk-forward calibration observation

- The committed walk-forward detail shows one eligible moneyline target date: Dec. 6, with 25 V1 observations trained on 119 earlier observations through Dec. 5. Four-Factor V2 has 122 settled moneyline observations overall but no target date with the required 100 earlier observations, so no V2 moneyline calibration fit was performed.
- On the 25 V1 target games, raw Brier/log loss were 0.192538/0.567268; the diagnostic logistic overlay worsened them to 0.206106/0.589068. Raw and no-vig market winner accuracy were both 76%; the calibrated overlay fell to 68%. The no-vig market scored 0.168413/0.503173 on those same 25 games.
- This is one target date and 25 games, so it is not enough to generalize. The date-block interval is unavailable with only one evaluation date. Keep `production_map_applied=False`; the new `moneyline_walk_forward_market_comparison.csv` will report the paired OOS sample but must remain insufficient until it reaches at least 100 paired games across at least two target dates.

### Identity and orientation corrections

- Market favorite evaluation now joins provider IDs to settled results using shared IDs where possible, otherwise ET date plus an unordered normalized team pair. It inverts no-vig home probability when provider home/away orientation is reversed.
- Moneyline model-probability evaluation now applies the same safe reversed-orientation correction only to full-game home-moneyline probabilities. Spread, total, and team-total markets retain ordered matching because their line/side transformations require separate treatment.
- Archive-derived aliases reconcile observed provider/schedule variants (Detroit/Detroit Mercy, ETSU/East Tenn State, IPFW/Purdue Fort Wayne, FGCU/Florida Gulf Coast, SIUE/SIU Edwardsville, and others). Regression tests protect these joins.
- Remaining data-quality work: classify all 43 schedule events without full-game moneyline snapshots, separate known non-D-I opponents from true D-I market gaps, and expand snapshot capture on dates/markets with thin coverage.

### Current promotion decision

- V1 remains the reference baseline for projections, but its moneyline probabilities underperform the no-vig market on this current paired sample.
- Four-Factor V2 is not promoted: it has not shown a statistically reliable advantage over the market, and its calibration overlay worsened on the first strictly later target date.
- Do not add matchup features or change probability outputs to chase these results. First accumulate more pregame snapshots and more settled, same-game model/market observations across additional dates.


### Reporting integration and validation status

- PR #188 adds archive-window schedule coverage so a market that has no snapshots on an entire day cannot hide that day by defining its own narrower date range. It also adds explicit identical-game V1/V2/market cohort coverage counts and match percentages.
- PR #191 adds `moneyline_walk_forward_market_comparison.csv`. It filters to full-game moneyline only, compares raw and strictly-prior-date calibrated probabilities with the no-vig market on identical OOS game IDs/outcomes, and uses target-date block bootstrap intervals rather than treating games on the same date as independent.
- A malformed literal-newline issue in tests was corrected in PR #186. GitHub Actions quality run #47905883198 completed both Python 3.11 and Python 3.12 compile and full unit-test jobs successfully. The production data-collection/report job was skipped because this was a push-triggered quality run; generated daily CSVs still need the next scheduled production run.

- The latest committed generated probability and walk-forward CSVs predate PRs #188/#191. The next production run must regenerate the schedule-aware market coverage, identical-game V1/V2/market cohort, raw moneyline market benchmark, and strictly walk-forward moneyline-versus-market report before their new output schemas can be treated as populated.

- PR #194 adds `missing_full_game_moneyline_schedule_events.csv`, an event-level list of scheduled games without a paired same-book, strictly pre-tip full-game moneyline quote across the complete archive date window. Only opponents with a verified non-NCAA-DI source are classified as such; every other event remains `UNRESOLVED`. The report also records archive dates and source URLs for each verified classification.
- The latest full CI run for PR #194 passed the complete unit-test suite on Python 3.11 and 3.12. The production collection/report job was skipped during CI; the new event-level CSV and refreshed identical-game cohort counts require the next scheduled or manually dispatched main-branch production run.

- PR #199 adds `market_snapshot_depth.csv`, one row per provider game/period/market, with strict pre-tip and post-tip row counts, missing timestamps, provider-versus-engine timestamp provenance, distinct effective capture timestamps, books/sides, paired same-book moneyline books, and home/away capture skew. The timestamp count is explicitly not represented as a provider run ID.
- GitHub Actions run #47907726407 passed compilation and the complete unit-test suite on Python 3.11 and 3.12. As with the other PR validation runs, production data collection was skipped; the new per-game depth CSV must be populated by the next scheduled or manually dispatched main-branch production run.


## December 7, 2026 — chronological accuracy uncertainty follow-up

- PR #200 adds date-block bootstrap 95% intervals to chronological_winner_confidence_bands.csv, retaining Wilson intervals as a binomial reference. Bootstrap resampling is by tip date, not by individual game, to account for same-date clustering.
- The report now includes distinct evaluation-date counts and date_block_ci_status. Bands with fewer than two dates explicitly report INSUFFICIENT_DATES; a Wilson interval alone must not be mistaken for date-cluster uncertainty.
- The analysis remains a retrospective winner-direction diagnostic grouped by absolute projected-margin magnitude. These bands are not calibrated win probabilities, expected value, or betting confidence levels.
- PR #200 passed the complete compile and unit-test gates on Python 3.11 and 3.12 (Actions run #47908074450). The production report job was skipped, so the updated date-block intervals have not yet been populated in a fresh generated report.
- PR #199 adds market_snapshot_depth.csv with per-game/period/market capture depth and timestamp provenance. This output also requires the next production run before new archive-depth totals can be claimed.
- Historical odds snapshots cannot be safely backfilled from current lines. Continue collecting timestamped pregame quotes prospectively; retain the existing Dec. 3-7 archive metrics as the last audited snapshot, not as a current-season full-history sample.
- Moneyline calibration remains diagnostic only. The last committed strictly chronological evaluation had only one target date and 25 V1 games; the overlay worsened both Brier score and log loss on that date. Do not deploy it or change production probabilities until a substantially larger multi-date out-of-sample sample beats both raw model and no-vig market with uncertainty intervals that support the improvement.

- PR #200 adds date-block bootstrap confidence intervals to chronological winner-accuracy bands while retaining Wilson intervals as a binomial reference. PR #203 corrects the block key to the Eastern local event date, so afternoon and evening tips on the same slate date remain in one cluster rather than being split by UTC midnight.
- GitHub Actions run #47908392891 passed the full Python 3.11 and 3.12 compile/unit-test gates. Bands with fewer than two distinct Eastern evaluation dates remain explicitly insufficient for date-block uncertainty estimates; the production report job was skipped in CI.

- PR #204 adds paired Eastern tip-date block bootstrap intervals to the identical-game V1/V2/market winner comparison while preserving the exact common settled-game cohort, game-level paired bootstrap intervals, and McNemar tests. The report records evaluation-date counts and explicitly marks missing or insufficient date metadata rather than dropping games from the point estimate.
- GitHub Actions run #47908995546 passed compilation and the complete unit-test suite on Python 3.11 and 3.12. The production report job was skipped in CI; refreshed identical-game comparison output will be generated by the next main-branch production run.


## December 7, 2026 — latest full production run #2440

Production workflow **#2440** (run ID `47929060489`) completed successfully on the `[daily-run]` path: Python 3.11 and 3.12 complete quality gates, production data collection, daily report generation, artifact publication, and snapshot/report commit all passed. Later workflow #2444 passed both quality gates but skipped production collection; #2440 is therefore the latest completed full production artifact in this validation snapshot.

### Current slate and research coverage

- NCAA's canonical D-I scoreboard contained 20 games; ESPN independently listed 20. The source union contained 23 event rows: 17 matched, 3 NCAA-only and 3 ESPN-only. Keep the NCAA 20-game slate canonical and investigate the six one-source-only records rather than silently merging or dropping them.
- Of the 23 union rows, 13 had both team ratings and a projection, 7 were missing a team rating, and 3 had unknown venue/neutral-site status. Unknown venue rows were not silently assigned home-court treatment.
- The odds provider matched 14 of the 23 union events. The current slate produced 1,300 normalized sportsbook market/price rows. The report listed 507 positive-raw-EV research candidates; these were not official recommendations. All probabilities remained uncalibrated, raw EV remained unverified, and zero rows were authorized as automated official bets.
- The 3,341-row analyst review intake remained entirely `NOT_REVIEWED`; no row had a human final decision. The 1,106-row decision ledger had `official_bet_authorized=False` for every row. This is not a completed independent handicap.
- The full-game market archive contained 23,532 rows over five Eastern event dates (Dec. 3–7). The latest archive-window schedule denominator was 255 events, with full-game pregame quotes on 203 (79.61%). H2 spread/team-total coverage remained materially thinner (90/255, 35.29%); H2 total coverage was 168/255 (65.88%). These are all-schedule, not D-I-only, rates.

### Current projection and market benchmark

- The daily report header records 167 eligible V1 settled pregame games and 142 eligible games for the latest Four-Factor V2 version. The V1 overall winner-direction result is 109/167 (65.27%); this is not a betting hit rate and is not evidence of positive EV.
- The strict timestamped ratings replay evaluated 163 identical V1/V2 games: V1 margin MAE 10.404 and total MAE 13.681; V2 margin MAE 10.159 (delta -0.245) and total MAE 13.840 (delta +0.159). This is diagnostic projection accuracy, not betting ROI.
- On the exact 135-game, three-date V1/V2/no-vig-market cohort, V1 and V2 each picked 91/135 winners (67.41%); the market favorite picked 98/135 (72.59%). V2-minus-V1 accuracy was 0.00 percentage points (game-bootstrap 95% CI -4.44 to +4.44; date-block CI -5.88 to +2.25). The market led both models by 5.19 percentage points on this small cohort. This is winner-direction accuracy, not ROI.

### Historical bet-selection results — strict 60-minute quotes

The selection backtest has only **three eligible evaluation dates** and remains `INSUFFICIENT_SAMPLE` against the minimum of 100 bets across 10 dates. Each selection uses one bet per game per pool, the most widely quoted exact line, the best recorded decimal price at that line, and a quote captured within 60 minutes of tip.

| Model | Rule | Bets | Record | Win rate | Net units | ROI |
|---|---:|---:|---:|---:|---:|---:|
| V1 | Top 5 | 11 | 7–4 | 63.64% | +2.565u | +23.32% |
| V2 | Top 5 | 11 | 5–6 | 45.45% | -1.445u | -13.14% |
| V1 | Top 10 | 21 | 9–12 | 42.86% | -3.655u | -17.40% |
| V2 | Top 10 | 21 | 10–11 | 47.62% | -1.880u | -8.95% |
| V1 | Top 20 | 41 | 19–22 | 46.34% | -5.218u | -12.73% |
| V2 | Top 20 | 41 | 21–20 | 51.22% | -2.054u | -5.01% |

- These small in-sample results are exploratory only; do not promote Top 5 or any probability threshold from them. The 60-minute chronological walk-forward report produced **zero eligible holdout bets** because there are not enough prior training dates and later holdout dates. Wider 120/180-minute windows are sensitivity diagnostics, not proof that older prices were executable.
- The 70%, 75% and 80% probability-threshold rows also remain insufficient and have mixed results by model/rule. No threshold has earned promotion. Do not describe the 63.64% V1 Top-5 point estimate as a reliable win rate or as evidence of an 80% system.

### V2/V3 and next run

- V1 remains protected production baseline. V2 remains shadow-only; its current same-game winner accuracy does not beat V1 or the no-vig market. The moneyline calibration overlay remains unapplied because prior walk-forward evidence did not establish improvement.
- V3 has zero confirmed neutral-site observations in its dedicated current summary; there is no validated V3 result. PR #224 has since added paired V1/V2 margin-total hybrid diagnostics, but workflow #2440 predates that merge. The next full production run must populate `hybrid_margin_total_backtest.csv` before any hybrid result is reported.
- No 80% win-rate or positive-EV claim is supported. Continue expanding timestamped pregame market history, improve schedule/market matching, resolve rating/venue gaps, and evaluate on later dates without relaxing freshness or provenance rules.

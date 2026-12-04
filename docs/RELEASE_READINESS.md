# Release Readiness — December 4, 2026

## Operational status

The automated research pipeline is operational on the repository's main branch.

- Main-branch CI unit tests passed in production run #1059.
- Daily data collection, report generation, artifact publication, and snapshot commit all completed successfully in run #1059.
- The report artifact is published by GitHub Actions and retained for 14 days.
- NCAA and ESPN schedules reconciled on the December 4 run: 21 games, 21 matching schedule rows, and no schedule-source discrepancies.
- The odds feed contained 18 unique matchups from 19 provider event IDs. Market freshness and source status remain visible; stale or unknown provider capture times are not promoted to current prices.
- The daily report includes the strict as-of V1/V2 replay summary and the game-level replay CSV.

## Model release decision

**V1 remains the production projection baseline. V2 remains shadow-only.**

This is deliberate. The earlier V2 interaction model has only 22 paired settled games, with essentially tied margin MAE and worse total MAE than V1. The new Four Factors V2 version has no eligible settled games in the strict as-of archive yet. The 1,811 older settled games predate the first archived pre-tip ratings snapshot and cannot be backfilled without future-data leakage.

The new walk-forward process is now collecting the evidence required for a valid future comparison. A 100-game threshold is the minimum review gate for calibration/promotion discussions, not a promise of profitability or an automatic promotion rule.

## Guardrails that remain active

- No uncalibrated raw model EV is represented as verified positive expected value.
- No official pick is authorized solely by V2 or by an unvalidated probability.
- No stale/untimestamped price is described as current.
- Empty injury coverage is unknown, not an all-clear.
- Missing travel, venue, player-impact, or tactical evidence remains explicitly unknown and blocks a fully researched designation.
- Aggregate ticket/money divergence is not labelled verified whale or sharp action.
- V1, V2, official recommendations, B-tier research leans, and user-placed tickets remain separate.

## Remaining research limitations

| Domain | Status | Release consequence |
|---|---|---|
| Timestamped V1/V2 replay | Operational; accumulating eligible settled games | No performance conclusion until sample grows |
| Probability calibration | Insufficient sample (prior archive: 22 observations per market) | No calibration claims or model-weight tuning |
| Four Factors coverage | Partial (363 of 365 rated teams in latest source audit) | Missing teams remain unknown; V2 stays shadow-only |
| Player availability | Sparse public coverage; player profiles are descriptive | No automatic injury point adjustment |
| Travel/body-clock | Not implemented as a verified quantitative feature | No travel-based projection adjustment |
| Venue/local tip | Partial schedule enrichment | Unverified venue/time-zone context remains unknown |
| Coaching/tactical review | Manual, source-backed requirement | A projection row alone is not a completed handicap |
| Market splits | Optional feed; latest production request rate-limited | No whale/sharp-money claims without evidence |

## Production verification checkpoint

The first updated-main production run on December 4, 2026 completed successfully and generated H1 outputs, but exposed a period-semantics defect: the collector had summed first- and second-half scores. Those rows have been quarantined. The clean period-one v2 archive was populated in the successful post-PR #102 production run.

## Critical first-half data correction — December 4, 2026

ESPN NCAA men's basketball period 1 is the first half; period 2 is the second half. The initial collector summed periods 1 and 2 and therefore archived full-game totals under halftime field names. The first production archive `data/first_half_history_quarantined_period_sum_invalid.csv` is invalid for H1 grading and must remain quarantined. PR #102 creates a separate `data/first_half_history_v2.csv` using period 1 only, requires period 2 to be present as a completion check, and tags each row with `score_basis=ESPN_PERIOD_1_FIRST_HALF_ONLY`. The evaluator rejects legacy rows. Do not use any v1 archive rows or claim first-half backtest results from them.

## First-half market research status — December 4, 2026

- PR #99 merged the append-only ESPN first-half results archive. It initially summed completed-game scoreboard periods 1 + 2, which was later found to be incorrect for NCAA basketball. The corrected v2 collector uses period 1 only, rejects incomplete/live/malformed data, deduplicates identical observations, and retains later score corrections as timestamped revisions.
- PR #100 merged separate H1 market probability diagnostics. The daily report writes `first_half_market_probability_results.csv` and `first_half_market_probability_summary.csv`; the evaluator can score H1 quotes separately from full-game markets using provider-captured pre-tip timestamps and schema-validated period-one scores. The first live production run contained 6,496 H1 quote snapshots but matched zero results because ESPN full display names did not align with sportsbook short names. PR #103 fixed the join; the next production run matched 172 H1 model-market outcomes.
- These changes do not create historical halftime outcomes. The archive starts collecting verified results prospectively; no first-half backfill is inferred from final scores.
- Pull-request and main push CI validated the unit tests, but push CI skips daily report generation. The first live production run populated `data/first_half_history_quarantined_period_sum_invalid.csv`, but those rows were contaminated by the period-summing error and are quarantined. PR #102 switches to `data/first_half_history_v2.csv`, uses period 1 alone, and requires explicit score-basis provenance. The post-PR #102 production run populated v2 with 29 verified games; the post-PR #103 run appended short-name metadata revisions, bringing the archive to 58 observations across 29 games and matching 172 H1 model-market outcomes.
- The H1 probability scales remain uncalibrated assumptions. A minimum of 100 matched settled H1 observations per market is a review threshold, not an automatic promotion rule. No H1 official-bet authorization or V1/V2 projection change is enabled.

## Definition of done

The **software pipeline** is operational when main-branch tests, scheduled data collection, report generation, artifact publishing, snapshot persistence, and fail-closed decision guardrails all pass. That operational milestone was achieved in run #1059.

The **model is not statistically validated as profitable**. That is a continuing evidence-collection task, not something code changes or retrospective use of current-season ratings can honestly complete. Keep V1 in production until a leakage-safe paired evaluation, probability calibration, and market-level results justify a change.

The corrected period-one collector was merged in PR #102 and validated in production. PR #103 aligns team labels and its post-merge production run verified the H1 result-to-market join.

PR #103 aligns ESPN result labels to sportsbook short team names and appends metadata-only revisions without dropping score history. The first live v2 run found 6,496 H1 quote snapshots but zero matched outcomes; the post-PR #103 run matched 172 outcomes. Each model-market category currently has only 21–22 observations, so the scorecard is diagnostic only and must not be used to authorize wagers or claim calibration.

## Current first-half production validation — December 4, 2026

- Production run #1128 completed successfully after PR #102: 29 completed games, explicit ESPN period-1 scores, and `score_basis=ESPN_PERIOD_1_FIRST_HALF_ONLY`.
- PR #103 corrected ESPN-vs-sportsbook short-name alignment. The next production run appended metadata-only name revisions, preserving original rows and scores; v2 now contains 58 observations across 29 events (two name revisions per event).
- The latest report contains 6,496 archived H1 quote snapshots and 172 matched model-market outcomes across V1/V2 and four H1 markets.
- Per model-market sample sizes are 21–22, below the 100-observation review threshold. Results remain diagnostic, uncalibrated, and ineligible for official-card authorization. No projection or V1/V2 promotion rule changed.

PR #104 adds a fail-closed descriptive travel pipeline: current-season ESPN home-venue IDs, Census 2024 city internal points, great-circle distance proxies, and venue-local tip/timezone context. Actual driving/flight duration is intentionally not inferred, and no model adjustment is applied. A post-merge production run must verify real source coverage before this capability is considered operational.

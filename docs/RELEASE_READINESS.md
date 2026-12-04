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

The first scheduled runs on December 4, 2026 occurred before the first-half archive and scoring changes were merged. Unit-test CI therefore does not establish live archive coverage. A production collection run on the updated main branch is required to verify the ESPN scoreboard payload, append `data/first_half_history.csv`, and generate the separate H1 diagnostic outputs. Until that run completes successfully, live H1 archive status is unverified.

## First-half market research status — December 4, 2026

- PR #99 merged the append-only ESPN first-half results archive. It uses explicit completed-game scoreboard period scores (periods 1 + 2), rejects incomplete/live/malformed data, deduplicates identical observations, and retains later score corrections as timestamped revisions.
- PR #100 merged separate H1 market probability diagnostics. The daily report writes `first_half_market_probability_results.csv` and `first_half_market_probability_summary.csv`; H1 quotes are scored separately from full-game markets using provider-captured pre-tip timestamps and the latest archived halftime score revision.
- These changes do not create historical halftime outcomes. The archive starts collecting verified results prospectively; no first-half backfill is inferred from final scores.
- Pull-request and main push CI validated the unit tests, but push CI skips daily report generation. The next scheduled production run must confirm real ESPN scoreboard line-score coverage and populate the archive before first-half market metrics can be interpreted.
- The H1 probability scales remain uncalibrated assumptions. A minimum of 100 matched settled H1 observations per market is a review threshold, not an automatic promotion rule. No H1 official-bet authorization or V1/V2 projection change is enabled.

## Definition of done

The **software pipeline** is operational when main-branch tests, scheduled data collection, report generation, artifact publishing, snapshot persistence, and fail-closed decision guardrails all pass. That operational milestone was achieved in run #1059.

The **model is not statistically validated as profitable**. That is a continuing evidence-collection task, not something code changes or retrospective use of current-season ratings can honestly complete. Keep V1 in production until a leakage-safe paired evaluation, probability calibration, and market-level results justify a change.

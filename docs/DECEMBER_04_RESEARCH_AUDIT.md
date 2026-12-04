# December 4, 2026 — Research Engine State Audit

This audit records the verified state of `main` after commit `edc1270229663a32f800be0afce1dd7ffcf2ae21`. It is an engineering/validation checkpoint, not a model-performance claim.

## Verified workflow state

- Workflow run #1579 (`47418693396`) completed successfully on `main`.
- Unit tests passed.
- The run was a normal documentation-triggered push. By workflow design, daily research generation, artifact publication, and snapshot commit were skipped because the event was neither scheduled, manually dispatched, nor tagged `[daily-run]`.
- Run #1578 (`47418093906`) completed the full daily pipeline: tests, daily generation, artifact publication, and snapshot/report commit all passed. It published artifact `ncaab-daily-research-report`.
- No open pull requests were present at the audit.
- Earlier run #1574 failed in unit tests; subsequent #1576, #1578 and #1579 passed. The current mainline test state is green.

## Current evidence and release gates

### Probability quality
- Full-game market probability diagnostics: 22 observations per V1/V2 market group.
- First-half market probability diagnostics: 21–22 observations per market group.
- These remain below the 100-observation review threshold. Fixed-width reliability bins, calibration-in-the-large, ECE and maximum bin gap are descriptive only. No fitted probability calibration map is active.
- Calibration must be assessed separately by period and market (spread, total, moneyline where available, and team totals); no market family may borrow another market's calibration.

### Model comparison
- Strict timestamped projection archive: 24 settled V1 games and 22 paired V2 games.
- Earlier interaction V2 on the paired sample: margin MAE 9.816 versus V1 9.840; total MAE 11.245 versus V1 9.769. This is not a demonstrated improvement.
- Current ESPN Four-Factor V2 model version has zero settled outcomes.
- The larger 1,238-game prior-day Torvik replay and experimental margin calibration are diagnostics, not substitutes for timestamped market-level validation or prospective betting evidence.
- V1 remains the production projection baseline. V2 and all experimental calibration overlays remain shadow/evaluation-only.

### Market history and CLV
- Append-only model-market history is present, but the current CLV result file has zero qualifying rows.
- CLV requires the same book, same market, paired opposite-side prices, and a qualifying pre-tip close proxy; changed lines are not treated as same-line probability CLV.
- The December 4 odds history contains provider snapshots around 16:42–16:49 UTC. The later HoopsAPI attempt at 19:01 UTC was rate-limited (HTTP 429), with a persisted cooldown state.
- A cached quote is not a fresh quote. Do not use stale snapshots to authorize a wager or claim closing-line value.

### Player availability and rotation
- Player-minute diagnostics cover 21,244 forecasts across 1,211 target games; season-average MAE 5.264 minutes versus last-five MAE 5.252. Recency weighting is not justified.
- Player-box ingestion reliability is stronger than player-impact forecasting. Historical injury/availability status and expected-minute changes are not yet reliably timestamped as-of tip.
- No automatic player point adjustment is authorized.

### Travel, rest and matchup context
- Travel and venue/local-tip fields are descriptive. Geographic distance is not travel duration, and the current sample does not establish predictive value.
- Four Factors, comparable opponents, and tactical/coaching research must be evaluated incrementally on chronological pregame-only samples before affecting projections.

## Critical work sequence

1. **Probability calibration:** build a strictly prior-date-only, market- and period-specific calibration evaluation/fitting path. Require adequate prior settled samples, both outcome classes, and walk-forward scoring. Report raw versus calibrated Brier score, log loss, calibration slope/intercept and uncertainty. Do not fit or apply maps on underpowered groups.
2. **Odds/CLV capture:** audit provider quota use and scheduled-run cadence; preserve every provider-captured timestamp and exact book/line/side. Track opening, current, and latest pre-tip observations separately. Distinguish a true close from a close proxy. Require unique-game sample counts.
3. **Availability/rotation:** source historical timestamped player status and lineup/minute changes. Join by stable player/team identity and estimate expected-minute deltas before estimating any point impact. Keep unknown as unknown.
4. **Feature validation:** paired, chronological ablations for Four Factors, matchup interactions, comparable opponents, travel/rest, timezone and local tip effects. Require incremental improvement with uncertainty bounds and sufficient sample size.
5. **Decision authorization:** retain candidate ranking, but authorize A-tier only when probability calibration, price freshness/quality, availability, pregame eligibility and qualitative evidence gates pass. Keep B-tier, watchlist and PASS distinct. EV remains a screening statistic until validated.
6. **Daily operations:** monitor end-to-end collection, report artifact creation, settlement, market-history growth, stale-feed incidents, and model-specific performance. A green test-only push is not a successful full production run.

## Non-negotiable controls

- Do not alter or replace V1 based on unvalidated research.
- Do not promote V2, experimental calibration, Four Factors, injury, travel or matchup coefficients without leakage-safe out-of-sample evidence.
- Never infer profitability, win rate, CLV or positive EV from projection MAE or raw uncalibrated probabilities.
- Preserve separate ledgers for official recommendations, B-tier research, watchlist, PASS and user-placed tickets.
- Prefer PASS over lowering evidence or price standards.

## Next verification

This documentation checkpoint is tagged to request a full main-branch daily run. Its result must be inspected separately for unit tests, data generation, artifact publication, snapshot commit, provider freshness, and generated report quality. A successful workflow alone does not imply a validated betting model.


## Additional CLV audit — selected-side spread orientation

A follow-up audit of the same-book CLV calculation found that spread point movement
was previously signed identically for both sides. HoopsAPI's normalized spread line
is the home-team handicap shared by home and away prices. A move from home -4.5
to -5.5 is favorable to a home -4.5 ticket but unfavorable to an away +4.5 ticket.
The point-CLV calculation now orients movement to the selected side: home uses
entry line minus close line; away uses close line minus entry line. Totals retain
over/under-specific orientation. A regression test covers the away-side case.

This changes only the diagnostic sign convention; it does not create new historical
observations, verify a true closing line, infer ROI, or change V1/V2 projections.
The odds-capture and sample-size limitations remain.


## Additional market-quality audit — moneyline cross-book pairing

The generated market-quality CSV showed moneyline quotes with missing line values
being assigned zero comparable books even when multiple books quoted the same side.
CSV parsing represents missing line values as NaN, while the comparator previously
treated only Python None as a no-line market. The comparator now treats paired NaN
values as the same no-line market, with a regression test confirming that moneyline
quotes can be compared across books. This corrects coverage and best-price diagnostics;
it does not change the odds feed itself or relax the decision layer's freshness gates.


## Full-pipeline verification — run #1609

Run #1609 completed successfully: 286 unit tests passed, daily generation completed,
artifact publication succeeded, and the generated snapshot/report commit was pushed.
The report confirmed that H1 probability diagnostics contained 172 matched settled
observations, while the walk-forward calibration summary unexpectedly contained only
full-game groups. The period-aware integration is being hardened to run the two
periods independently and concatenate their outputs, with a regression test.

The market-quality CSV showed zero fresh/comparable quotes because the latest
provider snapshot was approximately 4.1 hours old at report generation, beyond the
45-minute freshness window. This is correct fail-closed behavior, not evidence that
moneyline NaN matching failed: stale quotes remain visible in observed counts but
are excluded from current/comparable book counts. A regression test now makes this
explicit. The no-line moneyline comparator itself treats paired NaN lines as equal
when quotes are fresh.

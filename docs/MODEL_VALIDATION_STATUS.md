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

## Promotion rule

Do not promote V2 because it has more features, a better-looking projection, or a short run of wins. Promote only after a paired, leakage-safe, walk-forward evaluation shows a repeatable improvement in the relevant margin, total, probability-calibration, and market-betting metrics. If evidence is insufficient, keep V1 as baseline and V2 in shadow mode.

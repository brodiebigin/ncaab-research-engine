# December 6 model validation findings — no promotion decision

This note records the current repository backtest snapshot. It is descriptive and does not establish betting profitability. The available sample is small, the archived projection history is limited, and the historical reports do not yet establish a complete, independently graded record of all assistant recommendations.

## Current baseline and experimental comparison

From `reports/generated/backtest_summary.csv`:

| Metric | V1 baseline | V2 paired evaluation | Interpretation |
|---|---:|---:|---|
| Games | 138 | 136 | Paired subset differs from full V1 sample |
| Winner accuracy | 63.04% (87/138) | 64.71% (88/136) | Small descriptive lift only |
| Margin MAE | 9.723 | 9.635 | 0.082-point paired improvement |
| Margin MAE delta 95% bootstrap CI | — | -0.308 to +0.131 | Includes no improvement |
| Total MAE | 12.789 | 13.012 | 0.223-point paired deterioration |
| Total MAE delta 95% bootstrap CI | — | -0.198 to +0.635 | Includes no change |

The separately versioned `v2_four_factor_matchup_prior_v1_espn` subset has 113 games, 66.37% winner accuracy (75/113), 9.564 margin MAE, and 13.453 total MAE. It is not a like-for-like full-sample comparison with V1. Do not select it solely because its winner-accuracy percentage is higher.

## Error-pattern diagnostics

From `reports/generated/backtest_diagnostics.csv`:

- V1 margin bias is -3.077 points over 138 games; V2 paired margin bias is -2.945 over 136. Since errors are projected minus actual, negative bias means the model has underpredicted the home-team scoring margin on average.
- V1 total bias is +2.549 points; V2 paired total bias is +3.336. Positive bias means projected game totals have run high on average.
- V1 afternoon segment: 61 games, margin MAE 8.607, total MAE 11.921. Evening: 77 games, margin MAE 10.607, total MAE 13.476.
- For the versioned Four-Factor V2 model, afternoon: 60 games, margin MAE 8.768, total MAE 11.575. Evening: 53 games, margin MAE 10.464, total MAE 15.578.
- Large projected-margin buckets are too small for interpretation: V1 12+ points has only 5 games; Four-Factor V2 has 6. Do not add a favorite/large-spread filter based on these observations.

These are descriptive error segments, not causal evidence. Afternoon/evening differences may reflect schedule mix, opponent quality, neutral-site mix, data coverage, or other confounding. Do not use them to tune model parameters or filter bets without a prospective chronological validation.

## Decision

**No model promotion and no new automated betting thresholds.**

The paired bootstrap intervals include zero for both margin and total error changes. Winner accuracy is not a substitute for probability calibration or price-based profitability. Total projections currently show positive bias, and V2 does not resolve it.

Before any model or pick-filter promotion, require:
1. Chronological out-of-sample evaluation on a materially larger, stable sample.
2. Market-specific calibration and Brier/log-loss comparison against no-vig market probabilities.
3. Exact historical odds, book, line, quote time, and settlement for every candidate included in ROI/CLV evaluation.
4. Separate results for likely winners, spread sides, totals, first-half markets, and parlay legs.
5. Confidence intervals and sample sizes for every proposed segment/filter.
6. A complete recommendation ledger so the user's stated 4–14 run can be reconciled with the repository's recorded sample instead of silently substituting one for the other.

CI passing means code and tests pass. It does not mean the model is predictive or profitable.

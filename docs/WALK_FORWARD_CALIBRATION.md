# Walk-forward probability calibration evaluation

## Purpose

The engine now reports two distinct calibration research layers:

1. **Retrospective diagnostics** — reliability bins, calibration-in-the-large, Brier score, log loss, expected calibration error, maximum bin gap, and diagnostic logistic calibration intercept/slope.
2. **Chronological overlay evaluation** — a strictly prior-date-only logistic calibration overlay is estimated for a target date using only earlier settled observations from the same model version and market. All target-date observations are held out together.

Neither layer changes V1/V2 projections, live probabilities, EV, or official-bet authorization.

## Data contract

- Full-game and first-half observations are evaluated separately, with period included in the calibration grouping key alongside model version and market. Missing period labels in full-game rows are explicitly normalized to `full_game`.
- Model versions and market types are evaluated separately; markets are not pooled.
- Input probabilities originate from provider-captured pre-tip market-history snapshots and are collapsed to one comparable same-line median probability per game/model/market by the existing market scorer.
- Pushes, missing values, non-binary outcomes, invalid probabilities, and post-tip snapshots are excluded upstream or at the calibration boundary.
- The date field is the target game's local calendar date. Every observation on a target date is excluded from that date's training set.

## Walk-forward procedure

For each model-version/market group, and each target date in ascending order:

1. Select rows whose settled target date is strictly earlier than the target date.
2. Require at least 100 prior observations and both win/loss outcome classes.
3. Estimate diagnostic logistic intercept and slope from the prior sample's logit probabilities.
4. Apply that map only to probabilities for the target date.
5. Score raw and transformed probabilities on the target-date outcomes using Brier score and log loss.

The overlay is skipped when history is insufficient, a single outcome class is present, or the diagnostic fit is singular/non-convergent. The output records training sample size and latest training date so the temporal boundary is auditable.

## Output files

- `reports/generated/backtest_calibration_bins.csv`
- `reports/generated/backtest_calibration_summary.csv`
- `reports/generated/walk_forward_calibration_results.csv`
- `reports/generated/walk_forward_calibration_summary.csv`

The daily report's data-health section identifies whether chronological evaluation has enough prior history.

## Promotion policy

- A minimum of 100 prior observations is an initial research gate, not proof that a market-specific calibration model is stable.
- No fitted map is applied to production probabilities.
- No calibration overlay can be promoted based solely on in-sample fit or aggregate improvements.
- Review must compare raw versus calibrated Brier score and log loss on the same future observations, by market and period, with uncertainty and chronological stability assessed.
- Market-specific evidence must be sufficient; spread calibration does not authorize total or moneyline calibration, and full-game evidence does not authorize first-half use.
- V1 remains the production benchmark; V2 remains shadow-only. Decision-engine official authorization remains disabled until all independent evidence gates pass.

## Known limitation at implementation

The current settled market history is far below the 100-observation prior-training threshold for each model/market group. Therefore the new walk-forward evaluation is expected to report `INSUFFICIENT_PRIOR_HISTORY` until enough prospective settled data accumulates. This is the correct outcome; the threshold must not be lowered to force an overlay.

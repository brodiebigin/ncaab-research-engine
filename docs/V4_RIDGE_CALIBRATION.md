# V4 learned calibration experiment

Status: shadow-only research candidate. V1 production projections are unchanged.

## Hypothesis

V1's fixed efficiency/tempo projection may contain stable, learnable scale and venue residuals. V4 tests whether a small regularized regression can correct those residuals without hand-tuned matchup weights.

## Fixed experiment specification

- Inputs: V1 projected margin (or total), projected pace, and neutral-site indicator.
- Targets: actual home margin and actual game total, fitted independently.
- Estimator: standardized ridge regression; intercept unpenalized.
- Ridge penalty: alpha = 25.
- Training: expanding window, same season only, dates strictly earlier than each target date.
- Minimum training sample: 150 settled games.
- Same-day games are scored together and cannot train one another.
- V4 predictions are emitted separately from V1/V2 and cannot alter the production projection or official-pick eligibility.

## Evaluation

The replay reports V4 applied-game count, margin and total MAE, paired per-game error deltas versus V1 on the exact same applied games, 95% paired bootstrap intervals, and margin winner accuracy. Margin error is also compared with the existing prior-date linear-calibration overlay. Total error is compared with the V1 HCA-neutral total control.

A favorable point estimate is not enough. Review the confidence intervals, sample coverage, date-by-date stability, winner accuracy, and prospective strict pregame archive before any promotion discussion. No betting ROI or EV conclusion follows from a reduction in projection MAE.

## Failure policy

Missing/invalid features or fewer than 150 prior same-season games leave V4 at its V1 baseline prediction and mark it as not applied. V4 remains experimental even when its diagnostic sample exceeds 100 games. V1 remains the production baseline.

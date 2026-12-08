# V5 learned Four-Factor matchup model

Status: shadow-only experiment. V1 production projections and V2 fixed-weight logic are unchanged.

## Hypothesis

The current V2 Four-Factor matchup adjustments use fixed, hand-set coefficients. V5 tests whether historical pre-tip matchup data can estimate more useful coefficients for margin and total residuals.

## Features

For each game, team Four Factors are derived from completed ESPN team boxes strictly before the target game's Eastern date. The model builds two distinct feature vectors:

- Margin: home-minus-away matchup advantages for eFG%, turnover rate, offensive rebounding, and free-throw rate.
- Total: home-plus-away matchup opportunities for the same four factors.

This separation prevents the total model from treating home-side efficiency alone as a proxy for both teams' scoring environment.

## Training protocol

- Targets are residuals from the stored interaction-only V2 projection.
- Margin and total use separate ridge regressions and independent eligibility masks. Missing total features/results do not remove a valid margin training row, and vice versa. Current-date feature validity is checked independently for each output.
- The report records separate margin/total training counts and applied counts. Margin MAE and its paired comparisons use every margin-applied game; total MAE and its paired comparisons use every total-applied game. A separate fully paired count requires both outputs applied, and partial application is explicit.
- Expanding-window, same-season training; strictly earlier Eastern dates only.
- Same-day games are evaluated together and cannot train each other.
- Minimum 150 eligible prior games; fixed ridge alpha 25.
- No parameter fitting on the evaluation date, and no random train/test split.

## Reporting

V5 is compared with the V2 base and the fixed-weight Four-Factor adjustment on the exact same applied games. The replay reports applied sample size, margin/total MAE, paired error deltas and 95% paired target-date cluster-bootstrap intervals. The bootstrap resamples Eastern target dates and retains all eligible games within each sampled date, avoiding an independence assumption for same-day games. If fewer than two eligible dates exist, the interval is withheld. V5 results are diagnostic only; lower MAE alone does not establish betting edge or positive ROI.

## Promotion criteria

Do not promote based on a single aggregate point estimate. Require adequate applied sample size, favorable paired uncertainty intervals, stable date-block results, robust feature coverage, and subsequent prospective evaluation. V1 remains the production baseline.

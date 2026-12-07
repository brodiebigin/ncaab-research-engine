# Production validation refresh trigger

This documentation-only change requests the first standard production data collection and report generation on `main` after the audited research-pipeline updates.

The run must pass the Python 3.11 and 3.12 compile/unit-test gates before data collection. It uses the existing provider budgets and does not enable expanded alternate-market retrieval. Its purpose is to populate and audit the newly added market snapshot-depth, chronological winner-accuracy date-block, and identical-game V1/V2/market date-block reports.

This file has no effect on model logic, projections, coefficients, probability adjustments, or betting authorization. V1 remains production; V2/V3 remain experimental. Generated report results are diagnostics, not evidence of a betting edge by themselves.

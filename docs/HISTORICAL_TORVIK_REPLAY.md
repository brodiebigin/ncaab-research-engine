# Historical Torvik daily replay

## Source and storage

The replay uses the public `torvik_ratings_daily` parquet dataset published by
`llimllib/nba_data`. The upstream pipeline writes it under
`ncaam/torvik/torvik_ratings_daily/season=<season>/data.parquet`.

Upstream documentation:
- Dataset and join semantics: https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md
- Dataset builder, column schema, and time-machine behavior:
  https://github.com/llimllib/nba_data/blob/main/pipeline/torvik.py

## As-of policy

The time-machine row for date D represents Torvik's ratings **after D's games**.
For a game on date G, the replay selects only the snapshot dated G-1 (Eastern
calendar date). It never uses same-day or future ratings. This is a prior-day
post-game snapshot, not a same-day morning capture. The current season's archive
is downloaded as a dated parquet dataset and persisted locally so the daily
workflow can reuse it if the upstream source is temporarily unavailable.

Historical games are joined to ESPN venue metadata by Eastern date and unordered
team pair. Home/away orientation and scores are aligned to ESPN when the source
orientations differ. Unknown neutral-site status is excluded rather than treated
as a home game. If the NCAA feed rolls a tip just after midnight to 12:00 AM ET on the next
date while ESPN reports 11:59 PM ET on the prior date, the join permits an
adjacent date only when the displayed ET tip times are within two hours; other
cross-date matches remain unmatched.

The schedule's game date is interpreted in America/New_York if it contains a
timezone-aware timestamp. Team identity is normalized using the same alias
normalizer as the production projection model. Ambiguous normalized-team
collisions fail the replay rather than silently selecting a team.

## Models and interpretation

- V1 is the production adjusted-offense/adjusted-defense matchup baseline.
- V2 in this replay is the interaction-only experimental variant. The daily
  archive does not contain daily Four-Factor snapshots, so Four-Factor features
  are explicitly excluded.
- No parameters are fit on the replay outcomes.
- V1 and V2 do not use identical home-court treatment for totals. The report therefore includes an apples-to-apples control that subtracts V1's home-court offset from non-neutral totals before evaluating the V2 interaction effect.
- A separate walk-forward HCA diagnostic estimates the prior-date median residual gap between non-neutral and neutral games, shrinks it toward zero using prior sample counts, caps it at +/-5 points, and applies it only to non-neutral games. Same-day outcomes never enter the adjustment; this experiment does not alter production V1 or V2.
- A second evaluation-only overlay fits actual margin on projected margin using only prior Eastern dates, requires at least 100 prior games, blends the fitted line 50% toward the identity line, and caps each prediction adjustment at +/-5 points. It is reported separately for V1 and V2 and does not change production projections.
- The output is an evaluation dataset, not a betting ROI or edge claim.
- A sample below 100 games is labeled `INSUFFICIENT_SAMPLE`; even a larger
  sample is not a substitute for chronological multi-season validation.

## Outputs

- `reports/generated/torvik_daily_archive_backtest.csv`: one row per replayed
  settled game, including the prior-day snapshot date and V1/V2 errors.
- `reports/generated/torvik_daily_archive_backtest_summary.csv`: coverage,
  missing-snapshot counts, sample size, and paired error summaries.
- The source status is also included in the daily report's Data health section.

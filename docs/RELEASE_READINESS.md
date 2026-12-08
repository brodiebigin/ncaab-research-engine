# Release Readiness — December 8, 2026

## Current release decision — December 8, 2026

**User-facing model tracks: V1 Production and one consolidated V2 Challenger.** V1 remains the protected production baseline. V2 is shadow-only. Interaction-only, Four-Factor, V5 learned residuals, V6 adaptive alpha, venue and calibration are internal component experiments; they are not separate model families and are not automatically layered together.

The components for margin and total are assessed independently. Head-to-head V6/V5 comparisons require the intersection of rows where both components applied. Fixed-factor ablations use paired target-Eastern-date cluster bootstrap intervals; one-date samples do not receive confidence intervals.

### Evidence available before the latest research merges

The latest available production report (#2458, generated Dec. 8 before PR #240 and #241 merged) reported:
- V1: 180 settled games; margin MAE 10.586, total MAE 13.112, winner accuracy 66.67%.
- V2 Four-Factor: 155 settled games; margin MAE 10.541, total MAE 13.470, winner accuracy 67.74%.
- The eligible sets differ; do not compare these raw totals as if they were paired. The paired margin improvement was only 0.045 points and its uncertainty interval crossed zero. Total error was worse.
- A separate 41-game Four-Factor ablation showed a promising margin-only result versus interaction-only V2 (delta -0.711 MAE points; paired date-clustered 95% interval -1.220 to -0.220), but the total delta was +0.058 with an interval spanning zero. This is preliminary, small-sample evidence—not a release decision.

PR #240 added fair adaptive V6 comparisons: V6 is scored independently on its applied margin and total cohorts, and V6-vs-V5 head-to-head uses only the intersection where both versions applied. PR #241 unified fixed-factor uncertainty with target-date cluster bootstrap. Both merged after full Python 3.11/3.12 test gates passed.

**No post-merge historical replay of V5/V6 has yet been verified.** The scheduled data-collection run available during these merges began on the prior code revision. Do not claim adaptive-alpha improvement, promote any component, or treat it as a betting edge until a fresh run produces matched cohort metrics, eligible target-date counts and uncertainty intervals.

## Current mainline validation snapshot — December 4, 2026

The latest full production research run after the player-data reliability, historical venue, midnight-join, and calibration-reporting fixes was run **#1568** on main commit `8e785eb` (workflow conclusion: success; all unit tests, generation, artifact publication, and snapshot commit steps passed). Its key model-evaluation results are:

- **Venue-aware walk-forward sample:** 1,238 settled games from the public daily Torvik archive, using only the prior Eastern calendar day's post-game ratings snapshot. ESPN matched 1,503 of 1,811 settled schedule rows; five games required a near-midnight date rollover match. Unknown neutral-site status remains excluded (308 schedule rows unknown; 48 otherwise eligible games excluded for unknown venue).
- **V1 vs V2 interaction:** V1 margin MAE 11.584; V2 margin MAE 11.537 (only 0.047 points better). After matching home-court treatment, V2's total-MAE difference is 0.000 (95% CI -0.007 to +0.008). The interaction feature is not a meaningful demonstrated improvement.
- **Walk-forward home-court residual correction:** margin MAE 11.443 vs V1 11.584 (improvement 0.142; paired 95% CI 0.038 to 0.246 points), but winner accuracy falls from 73.7% to 72.5%. Keep this diagnostic shadow-only.
- **Walk-forward linear margin calibration:** prior-date-only, 50%-shrunk OLS calibration reduces V1 margin MAE to 10.725 (improvement 0.859; paired 95% CI 0.708 to 1.010) and V2 margin MAE to 10.693 (improvement 0.844; paired 95% CI 0.694 to 0.996), using the latest generated summary. This is a promising margin-forecast calibration result, not evidence of betting profitability or market edge. It remains evaluation-only pending prospective shadow validation.
- **Four-Factor ablation:** only 22 settled paired games; confidence intervals still include zero. No production feature promotion.
- **Player data reliability:** the post-PR #138 run successfully downloaded the SportsDataverse timestamp sidecars and direct season Parquet assets. Metadata verifies 40,770 completed player-game rows across 1,809 team-box-matched games, 9,030 season profiles, and a 99.94% team-box match rate. This validates ingestion reliability, not player-impact forecasting. **Player-minute baseline:** 21,244 forecasts across 1,211 target games; season-to-date mean MAE 5.264 minutes and last-five mean MAE 5.252 minutes. Difference is negligible; provider logs are not timestamped historical snapshots, so minutes remain exploratory and do not adjust projections.
- **Market validation:** no qualifying same-book near-close pre-tip observations in the strict CLV archive. Betting ROI, CLV, and positive-EV claims remain unverified.

**Release decision:** V1 remains the production projection baseline. V2 interaction, HCA correction, and linear margin calibration remain separate shadow/evaluation diagnostics. Do not promote a model or authorize wagers from margin MAE alone. Keep the full-game/H1 market, injury, and official-pick guardrails active.

The SportsDataverse player-box release-sidecar change (PR #138) is merged and was verified end-to-end in full production run #1568: timestamp sidecars and direct player/team Parquet asset downloads succeeded, completed player-game logs were verified, and the collector emitted fresh provenance metadata. The 8.7-hour source age was within the collector's freshness window at run time.


## Research-first decision and alternate-market update — December 5, 2026

- The decision ledger now treats V1/V2 as supporting screens. A negative model screen leaves the matchup open for independent analyst review; missing odds leave the matchup in an unpriced research state.
- Hard execution/integrity gates are separated from soft research gaps. Missing travel coordinates, incomplete tactical notes, sparse injury-feed coverage, uncalibrated probabilities, and model disagreement lower confidence or trigger review; they are not automatic final-game passes.
- Automated model-only wager authorization remains disabled. The human analyst route is available after the matchup thesis, strongest opposing case, material player availability, exact market mapping, and current executable price are independently reviewed.
- Added optional The Odds API event-level alternate-spread and alternate-total retrieval for a bounded shortlist. It is disabled by default to protect quota; enable with Actions variable `THE_ODDS_API_ALTERNATES_ENABLED=1` and optionally set `THE_ODDS_API_ALTERNATES_MAX_EVENTS` (default 8, capped at 20). Alternate quotes are included in exact-line market quality, movement history, V1/V2 market grading, and a separate report section.
- Regression tests cover alternate-line normalization/retrieval, negative model-screen handling, soft research gaps, and unpriced matchups remaining open for research while blocked from execution. Featured and alternate market probability samples are now scored separately; V1 is paired against each named V2 model version independently so model variants cannot be silently collapsed.
- **Validation caveat:** the latest retrieved CI run failed on an earlier revision because of a collector syntax error and an outdated test expectation. Those defects have been corrected in subsequent commits, but a fresh successful full test run has not yet been verified. Do not mark this code path production-validated until Actions completes successfully.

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

This is deliberate. The strict timestamped projection archive still contains only 24 settled V1 games and 22 paired V2 games, which is too small for robust model-selection conclusions. Separately, the public dated Torvik archive now enables a larger 1,238-game prior-day walk-forward projection replay. V2's interaction feature is only 0.047 points better on margin MAE and shows no apples-to-apples total improvement. The linear margin calibration overlay improves historical margin MAE, but it is evaluation-only and must be shadow-tested prospectively before any promotion discussion.

A 100-game threshold is a minimum review gate for calibration discussions, not a promise of profitability or an automatic promotion rule. Market-level validation, CLV, probability calibration, and prospective results remain required.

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
| Timestamped pre-tip V1/V2 archive | Operational; 24 V1 and 22 paired V2 settled projections | Too small for robust model comparison; separate 1,238-game prior-day Torvik replay is diagnostic only |
| Walk-forward margin calibration | Prior-date-only OLS overlay, 50% shrinkage, 100-game minimum, +/-5-point cap; improves MAE in current replay | Shadow-only; no production projection changes until prospective validation |
| Venue-aware Torvik replay | 1,238 games; 1,503/1,811 ESPN schedule matches; 5 midnight rollovers | 308 neutral-site statuses remain unknown; 48 otherwise eligible games excluded |
| CLV / betting ROI | No qualifying near-close same-book pre-tip sample | No verified CLV, ROI, or positive-EV claims |
| Probability calibration | Insufficient sample (prior archive: 22 observations per market) | No calibration claims or model-weight tuning |
| Four Factors coverage | Partial (363 of 365 rated teams in latest source audit) | Missing teams remain unknown; V2 stays shadow-only |
| Player availability | Sparse public coverage; player profiles are descriptive; player-minute baseline evaluation is exploratory and not timestamped-as-of | No automatic injury point adjustment or expected-minutes use until source timing and out-of-sample performance are validated |
| Travel/body-clock | Current slate has 21/21 games with both origins, destinations, and venue-local tips/timezones; PR #113 adds team-home-timezone tip-time history | No road/flight routing or projection adjustment; local-clock samples under five remain LOW_SAMPLE |
| Venue/local tip | Latest production run geocoded 21/21 venues and resolved 21/21 venue timezones/local tip times | Exact venue pins are used only when a verified venue-ID override exists; otherwise city/town points remain proxies |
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
- PR #114 adds `paired_model_market_comparison.csv`: V1/V2 are compared only on the same game, date, market, exact line, and settled outcome. It reports paired Brier/log-loss differences for both full-game and H1 markets, with missing/mismatched rows excluded. This is descriptive only; no fitting or promotion.


## Live travel-feed coverage — December 4, 2026

The travel pipeline is descriptive and fail-closed. It uses current-season ESPN/SportsDataverse home-venue IDs, official Census Places and County Subdivisions internal points, curated SportsDataverse place/venue points, and a small source-backed manual home-venue registry. Distances are great-circle distances between the resolved points; they are not road/flight distances or travel durations. No travel variable changes V1/V2 projections or bet eligibility.

Production coverage improved across successive live runs:
- PR #104 baseline: 19/21 game venues geocoded, 19/21 venue local-time contexts, 10/21 games with both team origins.
- PR #105 added the Census county-subdivision fallback and both schedule-side home-venue IDs: 21/21 destinations geocoded, 15/21 games with both origins.
- PR #106 added 41 curated place points and 5 exact venue pins. The following run reached 16/21 games with both origins.
- PR #110 added fallback records for Tennessee State (ESPN team ID 2634) and Hawaii (ESPN team ID 62). PR #111 corrected fallback precedence so manual evidence is used only after automatic exact-venue and city/state geocoding fail. The post-PR #111 production run (#47384276624) resolved Tennessee State at Gentry Complex using a curated building point and Hawaii at Bankoh Arena / Stan Sheriff Center using Honolulu's Census county-subdivision point.

Latest post-PR #111 production coverage: 21 games; 21/21 destination venues geocoded; 21/21 venue timezones/local tip times; 21/21 home origins resolved; 18/21 away origins resolved; 18/21 games with both origins. The source schedule contains 380 registered team venue IDs, 367 mapped city/state home-venue locations, 41 curated place points, 5 exact venue pins, 2 manual D-I fallbacks, and 27,336 county-subdivision names. The three remaining gaps are non-D-I opponents without registered home-venue IDs: Jarvis Christian, Wartburg, and Augustana (Illinois).

PR #112 added source-backed city/state-only fallbacks for those three opponents: Hawkins, TX (Jarvis Christian), Waverly, IA (Wartburg), and Rock Island, IL (Augustana). These records contain no hand-entered coordinates; their locations resolve through Census geography. The post-PR #112 production run (#47384920370) succeeded and reached 21/21 games with both origins, 21/21 home distances, 21/21 away distances, 21/21 destination geocodes, and 21/21 venue-local tip/timezone contexts. The three new city/state fallbacks all resolved.

The latest run mapped 370 home-venue city/state locations from 383 registered team venue IDs, loaded 41 curated place points, 5 exact venue pins, 5 manual team-home fallbacks, and 27,336 county-subdivision names. This is full coverage for the current 21-game slate, not a guarantee that every future team's origin will resolve; unknown locations remain fail-closed. No travel adjustment is applied to V1/V2 projections. Team-local biological tip-time history and actual road/flight duration remain separate future work.

## Team-home-timezone tip-time history — December 4, 2026

PR #113 adds a descriptive team-local clock layer. The current Eastern scoreboard tip is converted into each team's registered home timezone. Historical completed games are converted into the same team-home timezone, and only games strictly before the target tip are included (earlier same-day games may count; later same-day games are excluded). The dossier reports each team's local tip time/bucket, prior sample size, W-L record, and average margin for that bucket.

This is a home-timezone clock proxy, not an individual-player circadian model or a travel-acclimation model. Samples under five are labeled LOW_SAMPLE. The Eastern-clock buckets remain for comparison. No projection or wager adjustment is enabled. The post-PR #113 production run (#47386384746) succeeded: all 21 games have home- and away-team local tip times, timezones, and MORNING/AFTERNOON/EVENING buckets. It matched 117 home-team and 107 away-team historical observations in the current local-time buckets across the slate. Samples below five are LOW_SAMPLE; the counts are descriptive and do not justify a betting adjustment.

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

PR #105 expands travel geography coverage with Census county-subdivision internal points and home-venue IDs taken from both schedule sides. A new production run is required to measure the improvement in destination geocodes and team-origin coverage.

PR #105 production validation improved travel coverage to 15/21 games with both team origins and 21/21 destination geocodes. PR #106 adds curated campus/town points and exact ESPN venue pins, preserves geocode notes, and reports county-subdivision fallback health. A post-merge production run must validate the new coverage before any travel signal is used.

PR #106 post-merge production validation: 16/21 games have both team origins, all 21 destinations geocoded, 367 team home venues mapped, 41 curated place points loaded, 5 exact venue pins loaded, and the 2024 Census county-subdivision fallback loaded 27,336 names. Five games remain partial; four involve non-D-I opponents without a mapped registered home venue, and Tennessee State is the remaining D-I origin gap under investigation. No route-duration estimate or projection adjustment is enabled.

PR #107 retains registered team home venue IDs even when the schedule lacks city/state metadata, distinguishes unresolved IDs from missing IDs, and allows exact curated venue pins to resolve origins without guessed cities.

PR #109 added a provenance-bearing manual fallback for Tennessee State (ESPN team ID 2634) at Gentry Complex, Nashville. The first live run showed the automated schedule had a registered ID but no location, and the manual fallback was not selected. PR #110 corrects the fallback priority: schedule city/state mappings remain preferred, while ID-only records may use the sourced manual point. PR #110 also adds a city/state-only fallback for Hawaii (ESPN team ID 62) at Bankoh Arena / Stan Sheriff Center; the origin uses Honolulu's Census internal point, not an exact arena coordinate.

The post-PR #110 production run (#47383453758) resolved Hawaii through the Honolulu Census county-subdivision point but still did not resolve Tennessee State: the schedule supplied a city label that did not match the geocoder. Coverage improved to 17/21 games with both origins, 20/21 home distances, 18/21 away distances, and 21/21 venue geocodes/local tip times.

PR #111 now tries the sourced manual team point after both automatic exact-venue and schedule city/state geocoding fail, while preserving any valid automatic geo point. The TSU coordinate is a curated third-party building point, not a measured arena entrance. The Hawaii fallback uses an official team venue/city record and Census geography. Both are descriptive only; no road/flight duration or model adjustment is enabled. The next production run must confirm TSU resolves and Hawaii remains resolved.

PR #110 fills two remaining D-I ID-only home venues without overriding usable schedule locations: Tennessee State's Gentry Complex (curated building point) and Hawaii's Bankoh Arena at Stan Sheriff Center (Honolulu Census city/county-subdivision point). Registered ESPN home venue IDs are preserved. Post-merge production validation is required to confirm both origin lookups.

PR #110 is merged and its unit tests pass. The first post-merge production workflow was cancelled by concurrent-run handling, so Tennessee State and Hawaii origin coverage remains pending until a fresh daily run completes.


## Exploratory player-minute evaluation — December 4, 2026

The ESPN/SportsDataverse fallback can optionally expose validated per-game player logs after profile aggregation. The new diagnostic evaluates season-to-date mean minutes and last-five-game mean minutes on target games with at least three strictly prior Eastern game dates. DNP rows with zero minutes are retained, same-day and future games are excluded, and only player rows whose opponent team boxes show reciprocal final scores and opposite winner flags are admitted.

This is not a production expected-minutes model: provider historical publication timestamps are unavailable, completely absent player rows cannot be evaluated, and the current diagnostic is not used for injury adjustments, projections, or official-card decisions. The report labels small samples insufficient and performs no parameter fitting.


## Post-merge production verification queue — December 4, 2026

PR #114's exact-paired V1/V2 market scorecard and PR #115's exploratory player-minute walk-forward diagnostics are merged and have passed the complete unit-test suite. The next full daily run must validate their report outputs against the current provider snapshots. Player-minute scores remain exploratory because the source does not provide timestamped historical publication snapshots; no expected-minutes, injury, or projection adjustment is enabled.


PR #116 corrected the paired market evaluator to include moneyline markets, which have no numeric handicap line. The paired contract now requires the same game/date/market and settled outcome for moneyline, while spreads and totals still require the exact same numeric line. The next full daily run will regenerate the paired scorecard with moneyline included.


## Paired market diagnostics — production validation, December 4, 2026

The successful post-PR #116 daily run generated the exact-paired V1/V2 market scorecard, including moneyline. Every paired row has the same game, date, market, settled outcome, and (where applicable) exact numeric line; all eight market/period groups have zero unmatched rows, line mismatches, or outcome mismatches.

- **Full game:** 22 paired games per market. V1 has the lower Brier score in moneyline, away team total, home team total, and full-game total. V2 is marginally better only on spread (Brier delta V2−V1 = -0.000178). V2 is worse on full-game total by +0.038302 Brier and +0.085538 log loss.
- **First half:** 21–22 paired games per market. V2 has marginally lower Brier in spread, away team total, and H1 total; V1 is marginally better on home team total. Differences are small.
- All groups remain INSUFFICIENT_SAMPLE. Twenty-two games is not enough to infer stable calibration, profitability, or a model winner. No probability fitting, weight change, or promotion is allowed; V1 remains the production baseline and V2 remains shadow-only.

## Player-minute baseline diagnostic — production validation, December 4, 2026

The new exploratory evaluator produced 21,244 player-game forecasts across 4,389 players and 1,211 target games. Season-to-date mean minutes MAE was 5.264 (RMSE 6.651, bias -0.404); last-five-game mean MAE was 5.252 (RMSE 6.650, bias -0.300). The 0.012-minute MAE difference is negligible and does not justify a recent-form weighting. The underlying player-box feed has no historical publication timestamps; strict Eastern game-date cutoffs reduce leakage but do not establish true timestamped as-of availability. This is not an expected-minutes model and must not alter projections or injury decisions.


## Availability-alert evidence gate — December 4, 2026

PR #117 now extracts structured player/team/status identity and source game date from Tip-Off Status RSS. An alert is attached to a game only when its source event date matches the target game's date and its publication timestamp is valid, pre-tip, and no more than 48 hours old. Exact normalized player/team profile matching remains required; RSS items remain secondary, unverified notes. ESPN's public MBB injury feed returned no listed injuries on the latest production run, which is not an all-clear. No availability or point adjustment is automatic.


PR #117's first full production run passed. The 12 Tip-Off Status RSS items were enriched with player, team, status transition, and source game date. On the 21-game December 4 slate, zero alerts were accepted as current-game evidence; 12 team-related candidates were excluded by event-date/pre-tip freshness gates. ESPN's MBB injury endpoint remained empty. This is a coverage limitation, not an all-clear, and no player availability adjustment was made.


## Probability reliability diagnostics — December 4, 2026

PR #118 is merged. The daily pipeline writes full-game and first-half fixed-width reliability bins, calibration-in-the-large, weighted expected calibration error, and maximum bin gap from settled pregame probabilities. Pushes and invalid probabilities are excluded. Diagnostics are descriptive only: no calibration map is fitted or applied, small samples/bins are flagged, and no model promotion or wager authorization follows. The merge-triggered production run must verify generated outputs before this capability is considered production-validated.


## Model-market CLV diagnostics — December 4, 2026

The new model-market CLV layer evaluates only the model's positive-edge side at the first captured quote and compares it with the latest same-book pre-tip quote within 60 minutes of scheduled tip. No-vig probability CLV is compared only when the entry and closing quotes have the same line; if the line moves, only line-point CLV is reported. Each no-vig price requires both sides at the same book, timestamp, market, and line. Post-tip quotes, stale closes, single-snapshot games, cross-book substitutions, and incomplete opposite-side pairs are excluded. This is a close proxy rather than verified true close, does not infer placed bets or ROI, and has a 100-observation review threshold. No model or official-card rules change. A post-merge `[daily-run]` production run will verify actual generated coverage and report outputs before this diagnostic is considered operational.



## Market snapshot cadence for CLV coverage — December 4, 2026

The first production run after adding model-market CLV diagnostics completed successfully but produced zero qualifying close observations: the existing daily snapshot cadence did not provide a second same-book quote within 60 minutes of tip. The schedule is therefore expanded to ten UTC runs (12:00, then hourly from 16:00 through 00:00). The 45-minute odds cache limits this to at most ten HoopsAPI odds requests per day. This is intended to create a first quote plus a recent pre-tip quote for more of the slate; GitHub scheduled-run delays and provider coverage can still leave gaps. Book-level quotes are retained in the detailed audit, but aggregate sample thresholds count unique games only (one best positive-edge entry per game/model/market), not multiple books as independent observations. True close is not claimed. Verify actual capture coverage and CLV sample counts over successive production days before using the metric for model selection.



## Fresh production verification request — December 4, 2026

A fresh main-branch production run is required after the merged probability reliability and model-market CLV changes. The prior push-triggered run passed unit tests but correctly skipped the quota-consuming daily research step. The next tagged [daily-run] execution must validate actual generated calibration and CLV output coverage; an empty CLV result must remain a visible data-coverage finding, not a passing performance result.


Latest CLV regression suite: passed on December 4, 2026 after the same-line price/line separation and unique-game sample-count corrections. The next production run is expected to verify the new unique-game summary schema; the first run's empty CLV result remains a snapshot-coverage finding, not evidence of zero market movement.


## Production verification and CLV safeguards — December 4, 2026

A tagged main-branch production run completed successfully at 2026-12-04 18:56 UTC: unit tests, daily research generation, report artifact publication, and snapshot/report commit all passed. The report contains 24 settled pregame V1 projection games, 22 paired V1/V2 settled market games, 392 reliability diagnostics rows, and 21,244 exploratory player-minute forecasts. All probability/calibration and paired-market groups remain INSUFFICIENT_SAMPLE; V2 remains shadow-only and no model promotion is justified. The newest V2 model version has zero settled outcomes.

The production report recorded no qualifying model-market CLV observations. This is a data-coverage result, not zero CLV: the close-proxy requires a same-book pre-tip snapshot within 60 minutes of scheduled tip, and no current history rows met that requirement. The report also recorded HoopsAPI HTTP 429 with a 2.1-hour-old same-slate cache and Playbook HTTP 429 with no usable same-slate cache. These feeds remain visibly stale/unavailable and cannot authorize official-card decisions.

PR #120 is merged. Probability CLV is now suppressed when the handicap/total line changes; moved lines can contribute point CLV only. Exact same-line odds changes can contribute no-vig probability CLV when both sides are paired at the same book and timestamp.

PR #121 is merged. HoopsAPI failures now persist attempt state: HTTP 429 triggers a six-hour cooldown and other transient errors a one-hour cooldown. During cooldown the engine can use only an explicitly stale same-slate cache within the existing six-hour fallback window; stale data is never relabeled fresh. Unit tests passed on the PR branch.

Remaining evidence gates: accumulate sufficient timestamped pre-tip/near-close market snapshots; expand true chronological out-of-sample samples to at least 100 before calibration review; keep V1/V2 paired on identical games and prices; improve timestamped injury/rotation/minutes sources; and do not treat geographic distance as verified travel duration. No ROI/profitability claim or model promotion is supported yet.


A post-PR #121 production run is requested to verify the new HoopsAPI cooldown state is persisted after a rate-limit response and reused by subsequent scheduled runs. It must not retry a known 429 during the six-hour cooldown; any fallback remains explicitly stale.


PR #121 production smoke test — December 4, 2026, 19:01 UTC

The post-merge daily workflow completed successfully, including unit tests, daily research generation, artifact publication, and commit. HoopsAPI again returned HTTP 429; the run correctly used the 2.2-hour same-slate cache and persisted data/hoopsapi_attempt.json with status RATE_LIMITED and the 429 attempt timestamp. This establishes that the first failure is durably recorded. The next run should use the six-hour cooldown path rather than issuing another HoopsAPI request; the cooldown helper itself is covered by passing unit tests. Playbook's existing six-hour failure cooldown also remains active.

## Production run #1578 — player-minute cohort diagnostic — December 4, 2026

The latest full production workflow (#1578, commit `d3147a750f31cf7321d0a37b3895826d66cc6def`) completed successfully. Unit tests, daily research generation, report artifact publication, and snapshot/tracker/report commit all passed. The run published the new `player_minutes_walk_forward_slices.csv` artifact (20 descriptive slices) alongside the detailed player-minute forecasts.

The overall baseline comparison remains effectively tied: 21,244 forecasts across 4,389 players and 1,211 target games; season-to-date mean MAE 5.264 minutes (RMSE 6.651, bias -0.404) versus last-five mean MAE 5.252 (RMSE 6.650, bias -0.300). The 0.012-minute MAE difference is negligible and does not justify a recency-weighting change.

The role slices reveal a consistent descriptive pattern when grouped by the forecast's own expected-minute band:

| Forecasted role band | Season-mean n / MAE / bias | Last-five n / MAE / bias |
|---|---:|---:|
| Under 5 minutes | 716 / 3.681 / -2.215 | 754 / 3.756 / -2.318 |
| 5 to under 10 | 2,446 / 4.827 / -0.889 | 2,508 / 4.826 / -0.974 |
| 10 to under 20 | 7,768 / 5.478 / -0.360 | 7,589 / 5.448 / -0.343 |
| 20 to under 30 | 8,251 / 5.462 / -0.517 | 8,063 / 5.466 / -0.396 |
| 30 or more | 2,063 / 4.731 / +1.087 | 2,330 / 4.814 / +1.554 |

Bias is forecast minus actual minutes: negative values indicate underprediction; positive values indicate overprediction. The low-role cohort is underpredicted on average, while the 30-plus-minute cohort is overpredicted. These are descriptive slices of repeated player-game observations, not independent samples; no clustered uncertainty interval or prospective confirmation is available. They do not establish that a role-specific correction will improve future forecasts.

Zero-minute outcomes are especially uncertain: 86 observations (83 players, 76 target games), with MAE 7.243 minutes for the season mean and 7.105 for the last-five mean. This group is flagged LOW_SAMPLE. Missing player rows and players absent from the provider feed cannot be evaluated as DNPs, so the result is not a validated inactive-player detector.

**Decision:** no player-minute coefficients, role adjustments, expected-minutes projections, injury adjustments, or production weights are changed. The provider logs still lack historical publication timestamps; strict prior Eastern game-date filtering is not equivalent to a timestamped pre-tip snapshot. The next worthwhile step is prospective capture of timestamped player availability/rotation inputs and evaluation on future games, with player- and game-clustered uncertainty. Until then, keep this diagnostic exploratory and do not use it to authorize wagers.



## Follow-up engineering verification — December 4, 2026, 20:59 UTC

Full daily run #1609 completed successfully: 286 tests, daily research generation,
report artifact publication, and snapshot/report commit all passed. A subsequent
push-only run #1614 passed 288 tests after adding two regressions and a stricter
period-specific calibration orchestration path; it did not run daily generation.
A tagged [daily-run] validation is required to verify the regenerated report.

The generated historical Four-Factor ablation currently covers 22 games with no
missing factor snapshots. Relative to interaction-only V2, the Four-Factor adjustment
reduced margin MAE by 0.402 points and total MAE by 1.231 points, but both paired
95% confidence intervals cross zero (margin: -0.984 to +0.180; total: -2.821 to
+0.427). Against V1, margin MAE is lower by 0.400 and total MAE by 0.285, again
with confidence intervals crossing zero. This is an encouraging exploratory signal,
not a statistically established gain; the feature remains shadow-only and the
22-game sample is not a basis for promotion.

The full-game/H1 walk-forward calibration report is being regenerated through two
independent period-specific evaluations, then concatenated. The preceding report
had 172 matched H1 probability observations in its H1 scorecard but omitted H1 from
the walk-forward summary; the new integration test explicitly requires both periods
and separate market groups.

Odds freshness remains the main operational blocker. The latest snapshot was about
4.1 hours old at report generation; the 45-minute quality window therefore correctly
reported zero fresh and zero comparable books, even where multiple stale moneyline
quotes were observed. HoopsAPI had persisted a 429 rate-limit attempt at 19:01 UTC
and correctly entered a six-hour cooldown. No stale quote may be used to authorize
a bet or to claim CLV. Model-market CLV remains empty because no qualifying same-book
near-tip close proxy was captured.


## December 4, 2026 — current engineering addendum

The December 4 daily research workflow was previously verified on run #1618, but its readiness notes were stale in places and should not be read as validation of later code changes. A subsequent odds-cache integrity fix now validates every cached sportsbook quote independently against its provider capture timestamp. Stale, invalid-timestamp, and future-dated rows are excluded even when another row in the same cache file is fresh. Daily feed-status details report the rejected-row count. Regression tests cover all three cases; the unit-test step in run #1622 completed successfully.

Run #1622's full daily generation had not completed at the time of this update. Its result, artifact publication, and snapshot commit remain pending verification. The workflow now has a 45-minute job-level timeout so a stalled collection/generation process cannot remain active indefinitely. This is an operational guardrail, not proof that the underlying provider or generation bottleneck has been resolved.

V1 remains the production projection baseline and V2 remains shadow-only. No current official bet is authorized by this code change. Calibration, near-close same-book CLV, player-impact validation, and complete source-backed matchup research remain outstanding evidence requirements.

## Secondary odds fallback engineering — December 4, 2026

The optional The Odds API adapter is now integrated behind the primary HoopsAPI feed. It supports full-game moneyline, spread and total quotes, preserves bookmaker-level market-update timestamps, and uses a separate 45-minute cache. The fallback is invoked when the primary has no quote inside the 45-minute provider-timestamp freshness window, including when a stale primary cache is retained for research. Fresh primary quotes suppress secondary requests to conserve quota.

The adapter's normalization, date-boundary, quote-timestamp, cache-freshness and stale-primary fallback tests are being validated through GitHub Actions. The workflow exposes THE_ODDS_API_KEY, but live secondary-provider coverage has not been demonstrated until that repository secret is configured and a full daily generation succeeds. This is not yet evidence that the live market feed is redundant in production.

ESPN injury rows now retain endpoint identity, collection timestamp and an explicit unconfirmed-availability classification. This improves provenance but does not add a comprehensive official injury source. Empty ESPN or Tip-Off Status feeds remain unknown, not an all-clear.

No model weights, probability calibration, official-card gates or V1/V2 promotion rules were changed. V1 remains the production baseline; V2 remains shadow-only.

## Integrated pipeline verification request — December 4, 2026

A tagged full daily run is requested after the secondary odds fallback and injury provenance changes. It must validate report generation, candidate discovery, stale-primary behavior, secondary-key visibility, and saved research artifacts. If THE_ODDS_API_KEY is not configured, the report must show the fallback as not configured rather than implying live redundancy. A successful unit-test-only run does not count as full integration verification.

## Final integrated verification — December 4, 2026, 22:09 UTC

Tagged production workflow #1651 (`5e754fe6`) completed successfully. All steps passed: dependency installation, unit tests, full daily research generation, report artifact publication, and commit of generated data/report snapshots. The artifact `ncaab-daily-research-report` was published and retained through 2026-12-18. The generated report and data are committed on main at `66a69d7bd38d992b2f0d879c12098bbdad452c24`.

### What the integrated run verified

- 21 NCAA D-I schedule rows reconciled with 21 ESPN rows, zero discrepancies; 21/21 venue metadata and neutral-site statuses were known.
- 18 matchups had HoopsAPI rows, but the feed was in a six-hour HTTP 429 cooldown; the retained same-slate quote cache was 5.3 hours old and therefore stale for decision use.
- The Odds API fallback was correctly reported `NOT_CONFIGURED` because `THE_ODDS_API_KEY` was not present in the Actions environment. No live independent price fallback was established.
- Market-quality status was `STALE`; 1,994 retained quote rows do not mean 1,994 current prices. Three scheduled games had no odds coverage.
- 17 games were pregame projection-eligible; three opponents were correctly classified outside NCAA D-I and not projected; one game had already started.
- ESPN injuries returned an empty feed, explicitly treated as unknown coverage. Tip-Off Status returned 12 selected-conference alert entries; none triggered automatic player adjustments.
- Candidate funnel: 961 PASS, 374 DISAGREEMENT_REVIEW, 303 WATCHLIST_REPRICE_REQUIRED. There were no B_TIER_RESEARCH rows because the available prices were stale. No official recommendations were authorized.
- Current V2 Four-Factor matchup version has zero settled outcomes. The older interaction V2 comparison has 22 paired settled games; V1 has 24. V1 margin MAE 9.840 vs interaction V2 9.816 (paired 95% interval for V2-minus-V1: -0.033 to +0.037); total MAE 9.769 vs 11.245 (paired interval: +0.019 to +1.796). This does not demonstrate a V2 improvement.
- Walk-forward probability calibration remains `INSUFFICIENT_PRIOR_HISTORY` across full-game and H1 groups (100 prior observations required; 22 current matched observations per full-game market and 21–22 H1). Model-market CLV summary remains empty: no qualifying same-book near-tip close snapshots were captured.

### Release decision

**Engineering pipeline: operational and integrated-run verified. Model release: NO-GO for V2 promotion or automated model-only wager authorization.** V1 remains the production projection baseline; V2 remains shadow/diagnostic. This is not a prohibition on an independently researched human recommendation. Stale market prices prevent execution until repriced; uncalibrated probabilities prevent validated model-EV claims; missing availability evidence lowers confidence and may block a decision when material. The human handicap must remain a separately documented decision.

### Remaining external evidence dependencies

1. Add `THE_ODDS_API_KEY` as a GitHub Actions repository secret, then run a tagged daily workflow to verify independent live pricing. The GitHub integration available to this session cannot create or inspect repository secrets.
2. Restore primary odds-provider availability or allow its six-hour cooldown to expire; verify a new provider-timestamped quote capture before considering prices actionable.
3. Accumulate prospective timestamped predictions, paired market prices and near-close snapshots. No code change can create historical close observations retroactively.
4. Accumulate at least 100 prior settled observations per probability market/period before calibration review; this is a minimum review gate, not automatic promotion.
5. Add authoritative, timestamped team/conference/player availability sources and validate player identity, role, and expected minutes before impact adjustments.

Do not describe the project as a calibrated positive-EV betting model until these evidence gates are met. The current production run demonstrates the system can collect, classify, report, and fail closed—not that its picks are profitable.

## Post-credential secondary-odds verification — December 4, 2026

The repository owner reports that the GitHub Actions secret `THE_ODDS_API_KEY` has now been configured. A tagged full daily run is being triggered after this configuration to verify the secret is available to the workflow, the secondary provider returns bookmaker quotes, provider capture timestamps pass the freshness checks, and the report records source-level market coverage. A configured secret alone is not proof of successful provider access. If the provider returns an authentication, quota, or coverage error, preserve the exact failure state and keep the market-quality/official-bet gates fail-closed.

This smoke test verifies data connectivity and quote provenance only. It does not validate prediction calibration, positive expected value, profitability, CLV, or V2 promotion. Those still require prospective timestamped predictions, same-book near-close observations, and settled outcomes.


## Latest code validation — December 5, 2026

- Commit `f8098e3dc27559fb65ab0bdcb6941a9a80e25289` completed GitHub Actions run #1730 (run ID `47537249008`) with conclusion **success**. The unit-test step completed successfully. The manual-dispatch workflow's daily generation, artifact publication, and data snapshot commit steps were skipped, so this is CI/unit-test validation, not a fresh live full-slate integration run.
- The alternate-market shortlist is now ranked after the investigative evidence layer is built. Its score only prioritizes scarce event-level alternate-market requests; it is not a betting edge or pick ranking. Alternate retrieval remains opt-in.
- The daily output now includes an explicit human analyst review queue, one `NOT_REVIEWED` row per scheduled game, with required thesis, countercase, availability, tactical, market/price, confidence, decision, and source/timestamp fields. Empty fields are not treated as neutral or completed research.
- **Project completion boundary:** the automated collection, model comparison, market diagnostics, candidate discovery, tracking, and analyst intake are implemented. The system does not autonomously establish a complete live tactical/availability handicap or authorize a wager. Human source-backed review and a fresh executable quote remain mandatory. Current calibration/CLV evidence is still insufficient for V2 promotion or model-only betting authorization.

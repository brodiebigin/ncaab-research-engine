# December 4, 2026 — Parallel V2 Remediation and Run Gate

## Verified repository state (21:17 UTC)

- Canonical repository: `brodiebigin/ncaab-research-engine` (the older `ncaab-research` name does not resolve).
- Production full research run #1615: GitHub Actions run `47423979668`, success; unit tests, daily generation, artifact publication, and snapshot commit all succeeded.
- Subsequent run #1617: GitHub Actions run `47425187373`, success for unit tests; daily generation was skipped because it was a normal code-push event.
- Run #1615 report: 21 NCAA/ESPN-reconciled games; 18 received ratings projections; three non-NCAA-D-I opponents were correctly excluded from D-I projections.
- Latest stored odds capture: 2026-12-04 16:50:05 UTC. It was already beyond the 45-minute decision-quality window at report generation. The HoopsAPI 429 cooldown is six hours; do not bypass it or relabel stale quotes as current.
- Current run reported Torvik live 403 with a validated 0.9-hour cache; ESPN/SportsDataverse team Four Factors fallback 363/365 rated teams; player-box ingestion 40,796 rows and 99.9% team-game joins; ESPN injury coverage sparse.
- Strict timestamped projection archive: 24 V1 settled games / 22 paired V2 games. Separate prior-day Torvik archive replay: 1,238 games; this is a diagnostic margin/total replay, not betting ROI or probability calibration.
- Current V2 Four-Factor model version has zero settled outcomes. Four-Factor ablation has 22 games and is underpowered.
- Probability calibration, market ROI, and qualifying same-book near-close CLV are not established. No official bet can be justified from raw EV.

## Parallel remediation workstreams

1. **Live market reliability:** preserve the 45-minute provider-capture freshness gate; respect the six-hour 429 cooldown; obtain fresh provider quotes after cooldown or add a separately licensed, timestamped fallback source with exact book/market/line matching. Do not synthesize current prices from stale caches.
2. **Calibration and model validation:** continue first-pregame snapshot collection; retain chronological, exact-paired V1/V2 scoring; separate the 1,238-game Torvik replay from the much smaller strict pregame archive; do not fit or promote probabilities until each market has adequate prior-only training and evaluation data.
3. **V2 feature validation:** keep Four Factors coefficients as research priors; preserve ablation outputs and prospective version-specific results; do not tune on the evaluation sample.
4. **Player availability and rotation:** keep empty injury feeds as UNKNOWN; source timestamped official team/conference and reputable reporter reports; do not translate season minutes/usage into expected minutes or point adjustments without validation.
5. **Matchup/tactical research:** the automated dossier is partial/descriptive. Each game needs source-backed tactical mechanisms, comparable opponents, counterarguments, and explicit unknowns before it can be called fully handicapped.
6. **Situational research:** keep rest, team-local tip, venue, and geographic distance descriptive; actual travel mode/duration and coaching effects remain unknown unless verified.
7. **Decision and tracking:** preserve V1 as benchmark and V2 as shadow-only; maintain separate official, B-tier, shadow, and user-placed ledgers; record price/timestamp and close where valid. PASS remains correct when hard gates fail.

## Release decision

The repository pipeline is operational, but the research evidence is not yet sufficient for V2 production promotion or official betting authorization. A successful Actions run proves software execution, not calibration, market edge, completed qualitative handicapping, or profitability. The next full run must refresh all available feeds, preserve unavailable/stale states, freeze eligible pregame V1/V2 predictions, and publish the complete diagnostic report.

## Implemented engineering fix — per-quote odds-cache freshness

The odds-cache reader previously validated the newest timestamp in a CSV but returned every row in that file. A fresh quote could therefore allow stale, invalid-timestamp, or future-dated rows from the same cache file to flow downstream. The cache reader now validates each row independently against the requested age window, returns only valid fresh quotes, and reports accepted/rejected row counts. Daily feed status details surface the rejected count for both normal cache reuse and stale fallback. Regression tests cover mixed-age rows, invalid timestamps, and future timestamps.

- Code: `collectors/odds_cache.py`
- Tests: `tests/test_odds_cache_row_freshness.py`
- Report integration: `app/daily.py`
- Initial post-fix unit-test run #1619: passed (the new regression test file is included in the next queued test run).
- Full pipeline validation: scheduled by the following `[daily-run]` commit; results must be checked before marking the integration verified.

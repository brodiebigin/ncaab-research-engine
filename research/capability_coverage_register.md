# Capability and Coverage Register

This register distinguishes a factor being named in the research protocol from it being collected, verified, and decision-ready. Status is intentionally conservative.

| Research domain | Current implementation | Status | What is still needed before decision-grade use |
|---|---|---|---|
| D-I slate and game identity | NCAA scoreboard plus ESPN cross-check; opponent classification exceptions | PARTIAL / ACTIVE | Stronger alias resolution, independent coverage audits, explicit postponement/reschedule history |
| Venue and home/away/neutral | NCAA schedule with ESPN venue enrichment | PARTIAL | Venue confirmation for unmatched games; tournament/site validation |
| Team strength | Bart Torvik adjusted offense, defense, tempo, cached with age reporting | ACTIVE / PARTIAL | Broader free-source cross-check; historical as-of ratings; uncertainty and source disagreement |
| Four Factors / shot profile | Free Bart Torvik team-season export with offense/defense eFG%, turnover, rebound, free-throw, and 3-point-rate context; validated and cached | ACTIVE / PARTIAL | Verify upstream coverage/freshness, preserve historical as-of snapshots, add opponent-adjusted matchup and game-level evidence; descriptive only until validated |
| Player availability | ESPN public injury endpoint plus Tip-Off Status selected-conference RSS | PARTIAL / SPARSE | Official team/conference and credible reporter coverage; player identity/status reconciliation; expected minutes and role impact |
| Player impact / lineups | Alert matching only; no automated on/off or rotation-impact model. Bart Torvik player export currently returns 403. A public NCAA PBP-derived player-box dataset for 2026-27 was identified, but its data-use license has not been verified and it is not ingested. | NOT IMPLEMENTED | Verify data-use terms; then validate player/team ID joins, game coverage, minutes, lineup combinations, usage, role and replacement estimates before any integration |
| Current-season game history | NCAA season-to-date results archive | ACTIVE | Ensure complete game coverage and preserve pregame snapshots of team strength |
| Comparable opponent style | Similarity summaries from current Torvik profiles and actual results | PARTIAL / DESCRIPTIVE | Contemporaneous pregame ratings; richer style dimensions; opponent-quality adjustment and out-of-sample validation |
| Rest and tip-time history | Rest-day and time-bucket summaries from archived game logs | PARTIAL | Venue-local time conversion, sample-size controls, opponent/venue adjustments |
| Travel and body clock | Unknown state emitted unless evidence exists | NOT IMPLEMENTED / GUARDED | Verified team/venue coordinates, route/time-zone calculations, itinerary evidence; never infer transport mode |
| Coaching and tactical matchup | Human review protocol only | MANUAL REQUIRED | Source-backed matchup dossiers, tactical tags, counterargument and timestamps |
| Market prices | HoopsAPI free-tier prices and snapshot history; new cross-book quote diagnostics for book count, median/range, best captured price, price dispersion, and timestamp quality | ACTIVE / PARTIAL | Verify live provider breadth and quote freshness; normalize line conventions; obtain true opener/close history; independently audit stale/crossed quotes |
| Aggregate betting splits | Playbook free-tier aggregate ticket/money shares | OPTIONAL / PARTIAL | Coverage/book count and freshness; never label as individual sharp/whale tickets |
| Referees / environment | Not integrated | NOT IMPLEMENTED | Verified assignments and adequate sample; only add if incremental value is demonstrated |
| Probability calibration | First-pregame projection archive and score-based backtest | ACTIVE / INSUFFICIENT SAMPLE | At least 100 settled games for review, then walk-forward calibration and uncertainty intervals |
| CLV / market quality | Latest pre-tip snapshot CLV tracker plus cross-book market-quality and same-book snapshot-delta diagnostics | PARTIAL | More reliable closing-line capture, consistent book/market matching, and larger timestamped history; diagnostics are not sharp-money or market-wide consensus proof |
| Portfolio and correlation | Separate official, B-tier, user-placed and performance ledgers | PARTIAL | Automated same-game/correlated exposure, stake limits, bankroll and price-limit audit |
| Integrated decision process | V1-first market research queue with explicit blockers; V2 diagnostic | ACTIVE / GUARDED | Complete source-backed evidence and calibrated probability before any official-card gate can open |

## Player-data source audit — December 3, 2026

- **Bart Torvik player advanced export:** current-season endpoint is returning HTTP 403 in production. Treat this as source unavailable, not an empty player pool.
- **SportsDataverse NCAA MBB player box:** a current 2026-27 parquet snapshot is publicly visible and contains per-player/per-game minutes, on-court possessions, traditional box stats, shot-zone splits, transition/half-court splits, and NCAA/ESPN player/team identifiers. The producer identifies stats.ncaa.org as its upstream source. The current-season manifest showed 39,836 player-game rows and a December 3, 2026 update.
- **License gate for the NCAA-derived file:** the producer repository does not expose a dataset-specific license in its root. The separate SportsDataverse repository's MIT license is not assumed to license NCAA-derived data assets. Do not ingest or redistribute this feed until the data-use terms are verified.
- **hoopR ESPN player box:** the separate hoopR-mbb-data repository explicitly licenses its data, code and documentation under CC BY 4.0. It publishes ESPN player-game box scores with ESPN athlete/team IDs, minutes, starts, DNP flags and traditional box stats. GitHub release metadata showed the 2026-27 parquet asset was refreshed on December 3, 2026 at 08:46 UTC and is about 1.2 MB. The generated documentation still reports only 20,992 rows and a November 13 publish date, so its row-count table is stale relative to the refreshed asset; actual row count and full coverage must be measured from the file. This is a viable free, licensed candidate for descriptive player-role context, subject to validating the actual parquet schema, row coverage, freshness behavior and exact identity joins before integration.
- **ESPN live player endpoints:** public documentation describes athlete game logs, stats and a by-athlete leaderboard, but the current-season MBB payload, pagination and stat-field mapping have not yet been tested in this engine. Do not substitute its data or model outputs without validation.
- Until a permitted source passes schema, freshness, identity, coverage, and reconciliation tests, player impact remains unavailable and must not trigger automatic point adjustments.

## What the current decision ledger means
- `RESEARCH_PRIORITY` means investigate this market first; it does not mean bet it.
- `DISAGREEMENT_REVIEW` means explain the model/market gap before any decision.
- `LOW_EDGE_WATCH` means the raw model screen is weak.
- `PASS_MODEL_SCREEN` means the raw model screen does not support further betting consideration.
- Every current ledger row remains `NOT_ELIGIBLE_FOR_OFFICIAL_CARD` while the model is uncalibrated and required evidence is incomplete.

Do not describe the whole operation as fully automated or fully researched until each domain's required evidence is actually available. Unknown and unavailable are valid outputs.

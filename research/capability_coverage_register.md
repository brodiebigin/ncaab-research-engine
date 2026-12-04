# Capability and Coverage Register

This register distinguishes a factor being named in the research protocol from it being collected, verified, and decision-ready. Status is intentionally conservative.

| Research domain | Current implementation | Status | What is still needed before decision-grade use |
|---|---|---|---|
| D-I slate and game identity | NCAA scoreboard plus ESPN cross-check; opponent classification exceptions | PARTIAL / ACTIVE | Stronger alias resolution, independent coverage audits, explicit postponement/reschedule history |
| Venue and home/away/neutral | NCAA schedule with ESPN venue enrichment | PARTIAL | Venue confirmation for unmatched games; tournament/site validation |
| Team strength | Bart Torvik adjusted offense, defense, tempo, cached with age reporting | ACTIVE / PARTIAL | Broader free-source cross-check; historical as-of ratings; uncertainty and source disagreement |
| Four Factors / shot profile | Free Bart Torvik team-season export with offense/defense eFG%, turnover, rebound, free-throw, and 3-point-rate context; validated and cached | ACTIVE / PARTIAL | Verify upstream coverage/freshness, preserve historical as-of snapshots, add opponent-adjusted matchup and game-level evidence; descriptive only until validated |
| Player availability | ESPN public injury endpoint plus Tip-Off Status selected-conference RSS | PARTIAL / SPARSE | Official team/conference and credible reporter coverage; player identity/status reconciliation; expected minutes and role impact |
| Player role context / impact / lineups | Torvik advanced profiles when fresh; otherwise CC BY 4.0 ESPN/SportsDataverse player-box fallback with minutes share, starts, recent minutes, shooting and box-score-estimated usage using matched team-box totals; low-sample and out-of-range percentages are withheld while uses per 40 minutes remains descriptive. Exact ESPN athlete/team ID joins. No on/off, lineup, replacement, expected-minutes or injury-impact model; no automatic point adjustments. | PARTIAL — ROLE CONTEXT ONLY | Validate multi-season lineup/on-off data, replacement minutes, rotation depth and expected-minute estimates before any impact model; keep all player data descriptive until tested |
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
- **hoopR ESPN player and team box:** integrated as the free fallback when Torvik's player export and fresh Torvik cache are unavailable. Both 2026-27 Parquet assets are checked through GitHub asset metadata and rejected if either is older than 48 hours. The parser validates documented schemas, season, player/team/game IDs, duplicates, minutes and minimum identity coverage; at least 95% of player team-games must join to a valid team box with plausible team minutes. It derives minutes share, starts, recent five-game minutes, shooting rates and a box-score usage estimate using matched team FGA, FTA and total turnovers; BPM and offensive rating remain null. ESPN injury alerts join by exact athlete ID plus team ID; other alerts use exact normalized player/team names. The dataset is CC BY 4.0 and its attribution/license are stored in source metadata and README. Cache use is limited to seven days; profiles older than 24 hours are marked stale and block injury-profile confidence.
- **SportsDataverse NCAA MBB player box:** a more current NCAA PBP-derived file was identified, but its producer repository does not expose a dataset-specific license. It is not ingested or redistributed until data-use terms are verified.
- **ESPN live player endpoints:** not required for the current fallback; no live endpoint is used.
- Until a permitted source passes schema, freshness, identity, coverage, and reconciliation tests, player impact remains unavailable and must not trigger automatic point adjustments.

## What the current decision ledger means
- `RESEARCH_PRIORITY` means investigate this market first; it does not mean bet it.
- `DISAGREEMENT_REVIEW` means explain the model/market gap before any decision.
- `LOW_EDGE_WATCH` means the raw model screen is weak.
- `PASS_MODEL_SCREEN` means the raw model screen does not support further betting consideration.
- Every current ledger row remains `NOT_ELIGIBLE_FOR_OFFICIAL_CARD` while the model is uncalibrated and required evidence is incomplete.

Do not describe the whole operation as fully automated or fully researched until each domain's required evidence is actually available. Unknown and unavailable are valid outputs.

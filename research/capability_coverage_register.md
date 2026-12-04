# Capability and Coverage Register

This register distinguishes a factor being named in the research protocol from it being collected, verified, and decision-ready. Status is intentionally conservative.

| Research domain | Current implementation | Status | What is still needed before decision-grade use |
|---|---|---|---|
| D-I slate and game identity | NCAA scoreboard plus ESPN cross-check; verified opponent-classification exceptions; observed NCAA/HoopsAPI state-name aliases reconciled (Tennessee State, Kansas State, Norfolk State) | PARTIAL / ACTIVE | Broader alias test corpus, independent coverage audits, explicit postponement/reschedule history |
| Venue and home/away/neutral | NCAA schedule with ESPN venue enrichment | PARTIAL | Venue confirmation for unmatched games; tournament/site validation |
| Team strength | Bart Torvik adjusted offense, defense, tempo, cached with age reporting | ACTIVE / PARTIAL | Broader free-source cross-check; historical as-of ratings; uncertainty and source disagreement |
| Four Factors / shot profile | Free Bart Torvik team-season export with offense/defense eFG%, turnover, rebound, free-throw, and 3-point-rate context; validated and cached | ACTIVE / PARTIAL | Verify upstream coverage/freshness, preserve historical as-of snapshots, add opponent-adjusted matchup and game-level evidence; descriptive only until validated |
| Player availability | ESPN public injury endpoint plus Tip-Off Status selected-conference RSS | PARTIAL / SPARSE | Official team/conference and credible reporter coverage; player identity/status reconciliation; expected minutes and role impact |
| Player role context / impact / lineups | Torvik advanced profiles when fresh; otherwise CC BY 4.0 ESPN/SportsDataverse player-box fallback with minutes share, starts, recent minutes, shooting and box-score-estimated usage using matched team-box totals; low-sample and out-of-range percentages are withheld while uses per 40 minutes remains descriptive. Exact ESPN athlete/team ID joins. No on/off, lineup, replacement, expected-minutes or injury-impact model; no automatic point adjustments. | PARTIAL — ROLE CONTEXT ONLY | Validate multi-season lineup/on-off data, replacement minutes, rotation depth and expected-minute estimates before any impact model; keep all player data descriptive until tested |
| Current-season game history | NCAA season-to-date results archive | ACTIVE | Ensure complete game coverage and preserve pregame snapshots of team strength |
| Comparable opponent style | Similarity summaries from current Torvik profiles and actual results | PARTIAL / DESCRIPTIVE | Contemporaneous pregame ratings; richer style dimensions; opponent-quality adjustment and out-of-sample validation |
| Rest and tip-time history | Rest-day and time-bucket summaries from archived game logs; rest days count full calendar days off (back-to-back = 0) | PARTIAL | Venue-local time conversion, sample-size controls, opponent/venue adjustments |
| Travel and body clock | Unknown state emitted unless evidence exists | NOT IMPLEMENTED / GUARDED | Verified team/venue coordinates, route/time-zone calculations, itinerary evidence; never infer transport mode |
| Coaching and tactical matchup | Human review protocol only | MANUAL REQUIRED | Source-backed matchup dossiers, tactical tags, counterargument and timestamps |
| Market prices | HoopsAPI free-tier prices and snapshot history; duplicate provider event IDs unified at matchup/date grain; quotes oriented to the unique canonical NCAA schedule row; ambiguous schedule orientation is left unresolved; cross-book diagnostics compare identical lines; feed-level STALE/CHECK/OK status and decision-ledger freshness both require provider capture timestamps | ACTIVE / PARTIAL | Improve live provider availability within the 10-request/day limit; obtain true opener/close history; independently audit stale/crossed quotes |
| First-half market outcomes | ESPN period 1 first-half score archived append-only in schema-v2 (legacy period-sum archive quarantined); separate H1 spread/total probability diagnostics against pre-tip market history | PARTIAL / AWAITING CLEAN V2 + H1 QUOTES | Run production after period-semantics fix and validate v2 rows; accrue matched settled H1 markets; no H1 odds quotes were present in the latest production snapshot; verify provider period coverage; at least 100 matched observations per market before calibration review; no historical halftime inference |
| Aggregate betting splits | Playbook free-tier aggregate ticket/money shares | OPTIONAL / PARTIAL | Coverage/book count and freshness; never label as individual sharp/whale tickets |
| Referees / environment | Not integrated | NOT IMPLEMENTED | Verified assignments and adequate sample; only add if incremental value is demonstrated |
| Probability calibration | First-pregame projection archive; margin/total MAE/RMSE/bias; market-probability Brier/log-loss by market; latest provider-captured pre-tip quote per book, collapsed to the most widely quoted common line | ACTIVE / INSUFFICIENT SAMPLE | At least 100 settled observations per market for review, then walk-forward calibration and uncertainty intervals; current sample is 22 observations per market and is diagnostic only |
| CLV / market quality | Latest pre-tip snapshot CLV tracker plus cross-book market-quality and same-book snapshot-delta diagnostics | PARTIAL | More reliable closing-line capture, consistent book/market matching, and larger timestamped history; diagnostics are not sharp-money or market-wide consensus proof |
| Portfolio and correlation | Separate official, B-tier, user-placed and performance ledgers | PARTIAL | Automated same-game/correlated exposure, stake limits, bankroll and price-limit audit |
| Integrated decision process | V1-first market research queue with explicit blockers; V2 diagnostic | ACTIVE / GUARDED | Complete source-backed evidence and calibrated probability before any official-card gate can open |

## December 4, 2026 market integrity follow-up

- PR #58 unifies duplicate sportsbook event IDs by Eastern slate date and normalized matchup before cross-book market-quality, movement, and decision joins. The original provider event ID remains preserved on each quote row.
- PR #59 requires provider-captured timestamps for market-quality freshness. Engine-observation time remains provenance only and cannot make a quote current.
- PR #60 refuses to choose an arbitrary schedule orientation when multiple canonical schedule rows match the same date/team pair; it records an explicit alignment status instead.
- PR #61 closes the downstream decision-ledger gap: market age is now calculated only from provider capture time, and engine-observation-only quotes add an explicit freshness blocker.
- The December 4 14:10 UTC report had 1,492 quote rows, 18 unique odds matchups from 19 provider event IDs, 18 of 21 schedule rows matched, and zero odds-only matchups. The 1,492-row provider snapshot was approximately 1.2 hours old, so market quality correctly reported STALE; no current price or sharp-money claim is justified from that snapshot.
- The current point-forecast sample remains V1 24 settled games and V2 22 paired games. V1 total MAE is 9.769; V2 total MAE is 11.245 (+0.946 worse). Market-probability diagnostics have 22 observations per market/model, below the 100-observation review threshold. No calibration fitting or weight changes are permitted.

## December 4, 2026 validation update

- PR #51 corrected rest-day arithmetic: consecutive-day games are 0 full days off; a two-calendar-day date gap is 1 full day off.
- PR #52 reconciled three real NCAA/HoopsAPI state-name variants. The December 4 run then matched 18 of 21 NCAA schedule games to odds with 0 odds-only games; the 3 unmatched games were verified non-D-I opponents (Jarvis Christian, Wartburg, Augustana (IL)).
- PR #53 added a feed-level stale-market status. The pre-fix December 4 snapshot contained 1,492 quote rows, but quote ages were roughly 60–68 minutes against a 45-minute freshness threshold. Those prices must not be described as current, and the feed should report STALE until fresh timestamped quotes arrive.
- PR #54 corrected probability scoring so books quoting different lines are not averaged into an incoherent synthetic probability/line. The most widely quoted common line is selected before scoring.
- Current settled point-forecast sample: V1 24 games; V2 22 paired games. V1 margin MAE 9.840 and total MAE 9.769; V2 margin MAE 9.816 and total MAE 11.245. V2 is essentially tied on margin and worse by 0.946 points on total MAE. This sample is too small to tune or promote either model.
- Market probability scorecard currently has only 21–22 observations per market. V1/V2 remain uncalibrated, parameter fitting remains disabled, and the official betting card remains blocked.
- No model weights, probability scales, or official-card gates were changed by these maintenance updates.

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

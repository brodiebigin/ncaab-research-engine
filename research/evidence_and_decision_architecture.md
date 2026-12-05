# Research Evidence and Decision Architecture

## Operating principle
Preserve `original_baseline_v1` as the immutable baseline. Keep `experimental_interaction_v2` separate. The research layer may challenge either projection but cannot silently alter model points, probabilities, or weights. New variables enter model training only after timestamp-safe, walk-forward, out-of-sample evidence demonstrates incremental value.

## Evidence record contract
Every material observation should be represented with:
- `game_id`, teams, market/period/side when relevant
- `factor_group` and `factor_name`
- `observation`, `direction` (supports / opposes / neutral / unknown / conflicted)
- `source_name`, `source_url`, `published_at_utc`, `collected_at_utc`
- `evidence_class` (official / primary data / reputable report / market observation / model inference / analyst hypothesis)
- `confidence` and `sample_size` where meaningful
- `expected_relevance` (high / medium / low) with a matchup-specific explanation
- `impact_estimate` only when defensible; otherwise null
- `review_status` (unreviewed / verified / contradicted / stale / unresolved)
- `projection_effect` must default to `NONE`; scenario adjustments are separate and never overwrite V1/V2.

Unknown is not neutral. An empty feed is not an all-clear. Conflicting sources remain visible. Retrospective season-to-date ratings must never be presented as historical pregame ratings.

## Full research universe

### 1. Schedule, identity, and integrity
Verify D-I membership, opponent identity, aliases, game date, start time, venue, home/away/neutral status, tournament/event format, postponements, cancellations, reschedules, doubleheaders, and NCAA/ESPN/provider reconciliation. Exclude started games from pregame analysis. Keep source coverage and unresolved mismatches visible.

### 2. Team strength and style
Collect offensive and defensive Four Factors (eFG%, turnover rate, offensive/defensive rebounding, free-throw rate) and shot-profile context when source coverage and freshness validate. Compare strengths to opponent defensive vulnerabilities with explicit sample and source metadata. Current Bart Torvik team-season factors are descriptive context only; they do not modify V1 margin, total, probability, or weights.
Track adjusted offense/defense, tempo, opponent strength, Four Factors (effective FG%, turnover rate, offensive rebound rate, free-throw rate), shot distribution, rim/3-point profile, transition frequency, half-court efficiency, defensive scheme indicators, rebounding, foul rates, and recent form with regression toward season strength. Distinguish predictive pregame inputs from descriptive retrospective summaries.

### 3. Player, lineup, and rotation
Use free Torvik player-season profiles when fresh. If Torvik is blocked and its cache is not fresh, use the CC BY 4.0 ESPN player-game box fallback mirrored by SportsDataverse only when its GitHub asset timestamp is no older than 48 hours. The fallback derives games, starts, minutes share, recent five-game minutes, shooting rates and a box-score-estimated usage rate using matched team-box totals. Usage uses player FGA + 0.44×FTA + turnovers against team FGA + 0.44×FTA + total turnovers, scaled by player and team minutes; it is not a play-by-play on-court usage model. Usage percentages are withheld when the estimate is outside 0–100 or the player has fewer than two games / 40 minutes; a separate uses-per-40 volume measure remains available. The fallback does not provide BPM or offensive rating. Asset ages above 24 hours are marked stale (even though the 48-hour hard source limit permits retrieval) and block confidence in the alert/profile match. Join ESPN injury alerts by exact athlete ID plus team ID; other alerts require exact normalized player/team identity. Season minute share and recent minutes are descriptive, not a projection of tonight's minutes. Never convert these profiles directly into injury point adjustments. Missing or ambiguous player matches remain unresolved; fallback caches older than 24 hours are stale and block confidence in the alert/profile join.
Verify availability, status changes, expected minutes, starting/closing role, usage, creation, shooting gravity, rim protection, rebounding, foul exposure, on/off impact, replacement quality, rotation depth, lineup continuity, transfers, freshmen, and role changes. Do not infer impact from player name or raw points alone. Record the source and update time; unresolved high-usage absences block confident decisions.

### 4. Matchup and tactics
Assess offensive actions versus opponent coverages, ball-screen defense, switch/drop/hedge, zone/man, pressure and turnover creation, transition defense, rim attempts/protection, spacing, offensive rebounding versus box-outs, size, foul-drawing versus foul-prone defenders, bench matchup, and coaching adjustment evidence. State the actual mechanism and counterargument; generic labels are not evidence.

### 5. Schedule, travel, and environment
Verify previous/next games, rest hours, consecutive road games, itinerary where public, verified route distance and plausible travel time, time-zone changes, venue-local tip time, altitude, arena familiarity, neutral-site travel, tournament compression, and weather only when it can materially affect travel. Do not substitute miles for travel time or assume flight/drive mode.

### 6. Timing and performance context
Compare early/midday/evening starts only with adequate samples. Convert to venue-local time; show sample size, opponent quality, venue mix, variance, and outlier sensitivity. Treat small-sample time splits as descriptive context, never a standalone handicap.

### 7. Market and price intelligence
Capture open/current/closing prices where genuinely available, timestamped movement, book dispersion, spread/total/moneyline/first-half prices, price limits, alternate lines, aggregate ticket/money shares, and injury-news timing. Compare price and implied-probability dispersion only at the identical line and side. Feed exact book/market/side/line quality matches into the decision ledger; unknown or stale timestamps, low same-line book coverage, line outliers, wide same-line price dispersion, or missing exact matches remain explicit blockers for review. Separate public splits from verified sharp activity. No paid individual wager feeds; no "whale" claim from aggregate divergence. Detect stale, crossed, malformed, or mismatched prices.

### 8. Officials and game environment
Referee crew and foul/pace tendencies may be considered only when assignments are verified and sample sizes support a stable estimate. Treat officiating, arena effects, weather, and other niche context as low-priority hypotheses unless evidence shows material relevance.

### 9. Human/contextual claims
Motivation, rivalry, revenge, fatigue, coach quotes, locker-room narratives, and media sentiment require concrete evidence and a plausible causal mechanism. Avoid narrative stacking and double-counting effects already embedded in team ratings or market prices.

## Decision process
1. **Integrity gate:** game identity, schedule status, venue, and market mapping.
2. **Baseline:** show V1 projection and V2 diagnostic separately; record current price and timestamp.
3. **Independent matchup review:** strongest supporting evidence, strongest opposing evidence, player/rotation impact, tactical mechanism, situational factors, and unknowns.
4. **Market challenge:** explain line movement and model/market disagreement; distinguish price movement from evidence of informed action.
5. **Uncertainty audit:** source quality, sample size, freshness, missing data, model disagreement, and scenario sensitivity.
6. **Decision:** pass / research priority / B-tier consideration / A-tier candidate only after all hard gates pass. A positive model EV is a screening flag, not proof of edge.
7. **Portfolio:** price limit, stake cap, correlation with existing positions, exposure, and whether the wager is official analysis or user-placed.

## Promotion and validation rules
- Do not present uncalibrated model probabilities/raw EV as validated edge or allow an automated model-only signal to authorize a wager. Human official recommendations remain possible when game identity, pregame status, exact market mapping, executable price, material availability uncertainty, and an independently supported matchup thesis are verified. Calibration governs model claims, not whether a human handicap can exist.
- Do not tune model weights on the same games used to report performance.
- Use chronological walk-forward evaluation and preserve the first genuinely pregame snapshot.
- Compare V1 and V2 on paired games; report sample count, MAE/RMSE/bias, calibration, Brier/log loss, and uncertainty intervals when enough outcomes exist.
- Evaluate market-specific performance and closing-line value separately from win rate and ROI.
- Include all recommendations and passes in the audit trail; never select only winning examples.
- A factor earns model inclusion only through repeatable incremental out-of-sample lift and stability, not intuition or backfit.
- If a feed is unavailable, record unavailable; do not fabricate coverage.

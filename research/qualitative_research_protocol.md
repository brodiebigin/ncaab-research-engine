# Qualitative Handicapping Research Protocol

## Purpose
The quantitative engine is the starting point, not the entire handicap. Every scheduled NCAA Division I men's game receives a separate investigative review before any game is promoted to an official recommendation. This protocol supplements, and does not replace or silently modify, `original_baseline_v1` or `experimental_interaction_v2`.

## Required game-by-game research

1. **Availability and rotation**
   - Check official team availability/injury information, conference reports, and credible beat reporters.
   - Record player, status, source URL, publication/update time, expected role/minutes, and whether the information is confirmed or unconfirmed.
   - Explain the basketball impact: usage, creation, rim protection, rebounding, spacing, defensive assignment, and replacement depth.
   - Use fresh Torvik player profiles when available. If the Torvik player endpoint/cache is unavailable, use the CC BY 4.0 ESPN/SportsDataverse player-box fallback only when its source asset is at most 48 hours old; assets older than 24 hours are marked stale and block profile confidence. Show minutes share, starts, recent five-game minutes, and team-box-calibrated box-score usage estimate separately from impact ratings.
   - ESPN injury alerts must match exact athlete and team IDs when present; otherwise require exact normalized player and team names. A mismatch stays unresolved.
   - The ESPN fallback usage estimate uses player FGA + 0.44×FTA + turnovers against matched team-box FGA + 0.44×FTA + total turnovers, scaled by player and team minutes. It is a box-score estimate, not an on-court/play-by-play usage model. Suppress the percentage when the estimate is outside 0–100 or the player has fewer than two games / 40 minutes; retain uses per 40 minutes as a separate volume measure. The fallback has no BPM or offensive rating. Do not infer either, and do not convert season role stats into expected minutes or an injury point adjustment.
   - An empty injury feed is UNKNOWN, never an all-clear. Do not assign a point adjustment without a defensible player-impact estimate.

2. **Travel, rest, and body-clock context**
   - Establish the actual venue, each team's previous game, rest interval, and itinerary where available.
   - Calculate straight-line or road distance only when both endpoints are verified; label the method.
   - Determine time-zone changes and local tip time only when venue/time-zone evidence supports it.
   - Do not equate miles with travel time or assume a team flew/driven without evidence.
   - Distinguish travel burden, short rest, altitude, and early local tip as separate hypotheses.

3. **Tip-time history**
   - Compare performance in morning, afternoon, and evening starts using current-season and multi-season samples where available.
   - Show sample size, opponent quality, home/road/neutral mix, and whether the result is driven by one outlier.
   - Convert start times to the venue's local time before interpreting body-clock effects. Eastern-time-only samples must be labeled as such.

4. **Current-season comparable matchups**
   - Identify opponents with similar pace, offensive style, defensive profile, size/rebounding, and pressure/turnover approach.
   - Compare the team's actual performance and explain which matchup traits transfer to the present opponent.
   - Separate stylistic similarity from opponent quality. Do not call a team "similar" based on record or ranking alone.
   - Use game logs and contemporaneous ratings when available; current ratings applied retrospectively are descriptive only and must be labeled.

5. **Coaching and tactical matchup**
   - Review recent rotation patterns, offensive actions, defensive coverages, press/switch/drop tendencies, transition priorities, rebounding choices, and late-game behavior.
   - Explain the specific tactical interaction: what one team can attack, what the opponent can take away, and whether either coach has shown an adjustment.
   - Cite source-backed observations; avoid generic labels such as "good defense" or "motivated."

6. **Schedule, venue, and situational context**
   - Verify home/away/neutral status, tournament format, venue familiarity, altitude if relevant, unusual tip times, consecutive road games, and schedule compression.
   - Motivation or rivalry narratives require concrete evidence and may not be used as a generic adjustment.

7. **Market intelligence**
   - Record opener/current line and timestamped movement where available, book-to-book price dispersion, and free aggregate ticket/money splits.
   - Aggregate money-share divergence is not proof of sharp or whale action. Never invent individual wager activity.
   - Explain whether the market move agrees with the independent handicap or creates a question to investigate.

## Evidence standards
- Prefer official team/conference statements and primary schedules; then reputable beat reporters and established data providers.
- Every material injury, travel, venue, or tactical claim needs a source URL and timestamp.
- Keep confirmed facts, credible reports, inference, and unknowns separate.
- If evidence is unavailable or contradictory, mark it UNKNOWN / CONFLICTED and explain the consequence.
- Do not silently omit a game. A missing research item is a visible coverage gap.

## How research interacts with the models
- Preserve V1 as the original baseline and V2 as a separate experiment.
- Present both raw projections before qualitative interpretation.
- For each factor, state whether it supports, weakens, or does not materially affect the model thesis, and why.
- Qualitative findings may trigger a manual re-check or a separately documented scenario projection. They must not be converted into arbitrary point changes or fed into model weights without an out-of-sample test.
- Keep model-only candidates, research-supported candidates, official recommendations, B-tier leans, and passes in separate buckets.
- A large model/market disagreement is a review trigger, not an automatic bet.
- No official wager is justified by a high model EV alone while probabilities remain uncalibrated or material availability is unresolved.

## Required final game dossier
For each game, the analyst should be able to answer:
- What does V1 project? What does V2 project? What is the market?
- What are the strongest matchup-specific reasons to agree or disagree?
- What do injuries and rotations change?
- What do travel, rest, and local tip time change?
- Which current-season comparable games are relevant, and why?
- What tactical adjustment or mismatch matters most?
- What evidence contradicts the proposed side/total?
- What price is playable, what would invalidate the wager, and what is the final A-tier / B-tier / pass decision?

A game is not considered fully researched merely because it has a projection, a positive EV estimate, or a row in the research CSV.


## Operational analyst intake (required for every daily slate)

The pipeline emits `reports/generated/analyst_review_queue.csv` with one row per scheduled matchup. This is a work queue, not a generated handicap. The row begins `NOT_REVIEWED`; the pipeline must never infer a completed review from model output or populated situational fields.

Before a game can be labeled official, complete all relevant intake columns: availability and role impact; offensive and defensive matchup thesis; pace/possessions; shot profile; rebounding/turnovers; comparable-game transfer; tactical interaction; schedule/venue context; strongest countercase; invalidation conditions; preferred market/side/line; verified book and current odds; maximum playable price; confidence; final decision; source URLs and UTC publication/update timestamps. If an item cannot be verified, write UNKNOWN or CONFLICTED and explain how it changes confidence or the price. Do not leave a blank and imply it was checked.

Only mark `review_status=COMPLETE` when the evidence and countercase are documented. Use `PASS`, `B_TIER`, `OFFICIAL_CANDIDATE`, or `REPRICE_REQUIRED` in `final_decision`; an OFFICIAL_CANDIDATE still requires explicit user approval before it becomes a tracked official wager. Preserve the original pregame queue and completed review as a timestamped artifact; do not overwrite history after tip.

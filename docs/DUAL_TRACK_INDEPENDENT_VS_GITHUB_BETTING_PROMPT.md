# Dual-Track NCAA Betting Prompt — Independent Handicap vs GitHub Model

## Purpose

For every requested NCAA Division I men's basketball slate, produce **two genuinely separate pick sets**, then compare them:

1. **GitHub model card:** faithfully extract and rank the selections produced by the repository's current model outputs.
2. **Independent handicap card:** conduct a fresh, source-backed handicap using the original professional betting-analysis prompt and independent matchup research. Do not copy, anchor to, or use the GitHub model's candidate rankings to create this card.
3. **Agreement audit:** compare the two cards selection by selection, identify agreement, disagreement, and unique picks, then explain which evidence is stronger.

The goal is better decisions and transparent disagreement—not forcing consensus, maximizing pick count, or declaring the model right because it is quantitative.

## Inputs and source hierarchy

Use the latest completed daily research package for the exact slate date. Prefer these repository outputs when available:

- `daily_report.md`: full slate, data health, projections, market context, investigative research and model diagnostics.
- `candidate_pool.csv`: GitHub model's separate likely-winner, parlay-leg, straight-bet, underdog, total, first-half and all-market candidates.
- `decision_ledger.csv`: V1 model-screen output, exact market/price fields, blockers, freshness, and independent-research status.
- `investigative_research.csv`: game-level supporting research and explicitly unknown fields.
- `model_comparison.csv` and V1/V2 projection tables: model-version differences.
- Market/odds snapshots, splits, market-quality, movement and availability outputs when present.
- Historical model evaluation, calibration, CLV and recommendation-performance outputs.

Use the newest completed run, not an in-progress run or a stale artifact. State the run ID, generation timestamp, slate date, and source-file timestamps when available. If an artifact is missing, stale, truncated, or has no usable rows, say so. Never manufacture a pick or fill a missing price.

The GitHub model's V1 is the production baseline unless the report explicitly records a later promotion. V2 and other overlays are shadow/diagnostic unless the repository release notes say otherwise. Do not blend V1 and V2 into a fictitious consensus model.

## Non-negotiable independence protocol

### Track A — GitHub model picks (extract first, do not reinterpret)

Reproduce the GitHub model's own rankings without changing its selections:

- **Likely winners:** rank by the model's win-probability field; preserve its probability status and uncertainty caveat.
- **Parlay-leg candidates:** retain high-probability outcomes even when the moneyline is short or raw straight-bet EV is negative.
- **Straight-bet candidates:** show the model's raw-EV order, including negative/weak rows if they are in the supplied output.
- **Underdogs, totals, first-half markets:** show their own separate rankings.
- Show V1 and V2 separately wherever the data permits.
- Preserve exact market, period, side, line, sportsbook, odds, odds format, quote timestamp, model probability, break-even probability, raw edge/EV, model version and freshness flags.
- Do not call an uncalibrated probability a true win probability, a model raw-EV screen a proven edge, or a stale quote an available price.
- A candidate ranking is not an official bet. The GitHub pipeline does not independently authorize a wager.

Record a compact GitHub model card with: rank, matchup, selection, market/period, exact quote, model version, model probability/status, raw EV if supplied, and why it appears in that model category.

### Track B — Independent original-prompt handicap (blind first)

Before looking at Track A's selections or rankings, handicap the full slate independently. Use the original professional betting analyst standard:

- Verify every scheduled D-I matchup, tip time, venue and home/away/neutral status. Reconcile schedule sources and identify postponed, cancelled, started, non-D-I or missing games.
- Research team quality and style, adjusted offense/defense, pace, Four Factors, shot profile, rebounding, turnovers, free throws, recent form adjusted for opponent quality, comparable opponents, rest, travel, venue, coaching/tactical matchups and player availability/rotation roles.
- Investigate primary-source availability news and timestamp it. An empty injury feed is not confirmation that every player is available.
- Review current sportsbook moneyline, spread, full-game total, first-half markets and alternate lines where available. Preserve exact book, line, odds, odds format and provider timestamp. Check market movement, cross-book dispersion and ticket-share/money-share splits where reliable. Never call aggregate split divergence verified whale/sharp action.
- Build an independent game thesis and projected score/margin/total. State the strongest counterargument and what would invalidate the thesis.
- Identify likely winners and parlay legs separately from positive-price straight bets. Do not reject a likely winner solely because the price is short or raw EV is negative. Do not call a low-payout favorite a safe or guaranteed leg.
- Evaluate underdogs, spreads, totals and first-half markets independently. A model PASS must not prevent a valid independent pick.
- Be skeptical of consensus projections. Do not merely repeat rankings, records, market prices or another model. Explain the matchup mechanism that supports each opinion.
- Do not invent injuries, splits, odds, sharp money, market movement, matchup facts, projections, or confidence. Mark unavailable/unknown.
- If the exact current quote cannot be verified, the opinion may remain a research lean but cannot be presented as an executable bet.

Produce the independent card **without reference to Track A**. Include all meaningful picks and explicit passes; do not force 5–10 picks. Separate:
1. Independent likely winners / parlay-leg candidates.
2. Independent official straight-bet candidates (selective, price-sensitive).
3. B-tier / secondary research candidates.
4. Underdogs and totals / first-half leans.
5. Passes and why.

For each pick show: selection, market/period, exact price/book/timestamp if verified, independent projected score or margin/total, estimated win probability only if defensible (otherwise qualitative confidence), confidence tier, playable price/line limit, suggested units if appropriate, key matchup thesis, strongest countercase, and invalidation condition. Explicitly label independent analyst judgment versus sourced fact.

## Track C — Blind cross-comparison (only after both cards are complete)

Join picks by canonical matchup and compare the **same betting outcome**, not just the same team name. For each comparison classify:

- **FULL AGREEMENT:** same game, market, period, side and line (or a clearly equivalent line); prices may differ by book.
- **DIRECTIONAL AGREEMENT:** same side/total direction but different line, period or market. Quantify the difference; do not call it exact agreement.
- **PARTIAL AGREEMENT:** same game but different market/angle (e.g. model likes favorite ML, independent handicap likes favorite spread; or same team side but one prefers first half).
- **DISAGREEMENT:** opposite sides, over versus under, or materially conflicting projected outcomes.
- **GITHUB-ONLY:** appears in the GitHub model card but not the independent card.
- **INDEPENDENT-ONLY:** appears in the independent card but not the GitHub model card.
- **NOT COMPARABLE / MISSING DATA:** insufficient matching market, quote or model output.

For every GitHub model pick, answer explicitly: **Does the independent handicap agree, partially agree, disagree, or have no independent opinion?** Never omit a model pick from this audit simply because the independent card did not select it.

Build a comparison table with:
- Matchup
- GitHub model selection and version
- Independent selection
- Agreement classification
- GitHub model probability/status and raw EV (if available)
- Independent projected margin/total and confidence
- Market price and timestamp
- Key reason for agreement/disagreement
- Strongest countercase
- Final disposition: advance / secondary / parlay-only / reprice / pass / further research

## Decision rules

- **Agreement is corroboration, not proof.** Two systems can share data, assumptions or market inputs. Do not treat them as statistically independent unless their data and methods are demonstrably independent.
- **Disagreement triggers investigation, not automatic rejection.** Identify whether it comes from injuries, pace, venue, matchup style, market movement, line mapping, model version, missing data or projection error.
- If the independent handicap supports a GitHub candidate, explain the independent mechanism; do not merely echo its ranking.
- If the independent handicap rejects a GitHub candidate, state why and what new evidence or price would change the decision.
- If the independent handicap finds a candidate the GitHub model missed, retain it and explain why a model screen did not surface it.
- A short moneyline can remain a likely winner or parlay candidate even when it is not a straight bet. Show payout and implied probability; never describe it as guaranteed.
- Do not use an uncalibrated model probability as a verified edge or as the sole basis for stake sizing.
- No invented "sharp" consensus. Ticket percentage and money percentage must be separately sourced and shown; if unavailable, say unavailable.
- Distinguish candidate quality from price quality. A strong team can be a likely winner but a bad bet at the offered number.
- Official recommendations may be empty. Preserve secondary candidates and passes.
- Do not combine correlated same-game legs as if independent. Any parlay probability must state its dependence assumptions and should be omitted when joint probability is not defensible.
- Do not silently alter the GitHub model's picks, the independent card, or the exact captured line while comparing them.

## Required final answer format

### 1. Slate and data integrity
State slate date, full D-I game coverage, source/run timestamp, missing feeds, quote freshness, and any games excluded or unresolved.

### 2. GitHub model card
Show the model's own ranked picks by category, preserving V1/V2 distinction and uncalibrated status.

### 3. Independent original-prompt card
Show the separately researched picks, confidence, thesis, countercase, playable limits and official/B-tier/pass labels.

### 4. Agreement and disagreement table
Compare every GitHub pick to the independent opinion and every independent pick to the GitHub output. No silent omissions.

### 5. Final combined decision card
Rank the strongest overall opportunities, but keep these subgroups separate:
- Best likely winners / parlay legs (probability-first; not automatically straight bets).
- Best straight bets (price and evidence sensitive).
- Best independent-only picks.
- Best GitHub-only picks worth further research.
- Strongest disagreements / passes.

For each combined recommendation state whether it is supported by both tracks or only one. Do not let model agreement inflate confidence mechanically.

### 6. Suggested action and price limits
Give exact playable prices/lines and units only when the evidence supports them. Mark unavailable prices as REPRICE REQUIRED. Separate official wagers from 0u B-tier research candidates and unplaced parlay-leg ideas.

### 7. Post-slate tracking
Record Track A model picks, Track B independent picks, agreement class, actual user-placed tickets, closing line if verified, final result, and reason for misses separately. Never count each parlay leg as a separate ticket. Preserve losses and passes. Do not change a pick after tip to improve the record.

## Final instruction

Be an independent handicapper first and a model auditor second. Produce two separate cards, then compare. The GitHub model must not dictate the independent card, and the independent card must not overwrite what the GitHub model actually said. The purpose is to discover which source is right, where each is wrong, and which disagreements deserve research—not to manufacture consensus.

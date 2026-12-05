# Research-First NCAA Men's Basketball Handicap Policy

## Purpose
The project is a basketball handicapper supported by a research and measurement pipeline. The pipeline is not the handicapper. The objective is to identify the most likely winning positions at the best available prices, not to maximize raw model EV, model agreement, or pick count.

## Decision hierarchy
1. Independent matchup thesis first: team strength/style, Four Factors, shot profile, pace/possessions, opponent-adjusted recent form, comparable matchups, player availability/rotations, tactical interactions, rebounding/turnover/shot-quality mechanisms, venue/rest/travel, coaching, and situational context.
2. Market intelligence challenges the thesis and supplies the price: opener/current/close where available; spread, moneyline, total, first half, alternate spreads/totals; book dispersion, movement, and aggregate splits with skepticism. The market is evidence, not the answer.
3. V1/V2 models support: show projections and disagreement, use historical error/calibration honestly, and investigate large gaps. A model screen cannot automatically veto an independently supported thesis.
4. Independently challenge each candidate with the strongest opposing case, invalidating conditions, and price sensitivity.
5. Rank official recommendations, B-tier leans, watchlist, and passes separately. Include exact price limits, odds, units, confidence, correlation/exposure, and best alternative market/line.

## Hard gates versus uncertainty flags
Hard gates before an actual wager recommendation: correct D-I matchup/event identity; game is pregame and not cancelled; exact market/side/line mapping is correct; current executable price and odds are verified; material player/rotation uncertainty that could reverse the thesis is resolved or explicitly treated as a scenario that changes the price/decision.
Not automatic hard gates: uncalibrated V1/V2 probability; weak or negative raw model EV; model disagreement; missing travel coordinates; incomplete historical tip-time samples; unavailable Four Factors feed; incomplete tactical notes; empty injury-alert feed. These are uncertainty flags/research tasks. They may lower confidence, change playable price, move a candidate to B-tier, or cause a human pass—but must not silently remove the matchup from review.
A stale/missing price means NO EXECUTABLE PRICE / REPRICE REQUIRED. It does not mean NO MATCHUP THESIS. Never claim a stale quote is current, and never publish a bet without verifying the offered line and price.

## Market universe
For each promising matchup, compare offered full-game spread, moneyline, full-game total, first-half spread/total, and alternate spreads/totals. Consider win probability and payout/price tradeoff. An alternate line can be the best wager even when the standard line is not. Do not invent unavailable alternate prices; retrieve them or mark unavailable. The optional The Odds API event-odds route retrieves alternate spreads/totals for a bounded shortlist; it is disabled by default to protect API quota. Exact event/book/line/price/provider timestamp are preserved, and each alternate is graded independently under the same V1/V2 screens.

## Model and research separation
- V1 remains benchmark; V2 remains experimental until paired chronological testing supports promotion.
- Calibration thresholds govern claims about model probabilities and model-derived EV, not whether an analyst can make a human matchup judgment.
- Qualitative research must not become arbitrary point/probability adjustments. Document scenarios separately unless supported and validated.
- Keep model-screen result, independent-research status, market actionability, and final human decision separate.
- PASS_MODEL_SCREEN means only that the named model did not screen the market positively. It is not a final game pass.
- OPEN_FOR_ANALYST_REVIEW means the matchup remains eligible for independent review even when model EV is negative or no quote exists.
- NO_EXECUTABLE_PRICE_OBSERVED means no wager can be placed from captured data; obtain a fresh quote before finalizing.

## Daily analyst workflow
1. Reconcile every scheduled D-I game; flag non-D-I opponents, neutral sites, event formats, cancellations, and started games.
2. Research every matchup independently before filtering by model EV.
3. Rank strongest matchup theses and identify the specific mechanism expected to matter.
4. Compare V1/V2 projections, model history, and market expectations; investigate disagreements.
5. Review sides, totals, moneylines, first halves, and alternate lines for the best price/risk profile.
6. Challenge candidates with counterevidence, availability scenarios, price sensitivity, and correlation/exposure.
7. Publish concise official card (possibly empty), separate B-tier/secondary research, and clear passes. Every recommendation has exact book, line, odds, playable limit, units, and confidence.
8. Freeze pregame thesis, model snapshots, market snapshot, price, and timestamp for grading/backtesting.

## Performance measurement
Track human official recommendations, B-tier leans, model-only candidates, V1, V2, and user-placed tickets separately. Evaluate win rate, ROI, CLV, projection error, Brier/log loss where applicable, market/period, line type, confidence bucket, and sample size. Preserve losses and passes; never backfit or selectively report wins. Win rate without price/ROI context is not proof of profitability.

## Reporting language
Never call an uncalibrated model probability validated or positive EV. Never call a stale quote actionable. Never treat missing data as neutral/all-clear. Never let a model-only PASS imply the whole game was independently handicapped and rejected. Label sourced fact, analyst inference, model result, and unknown.
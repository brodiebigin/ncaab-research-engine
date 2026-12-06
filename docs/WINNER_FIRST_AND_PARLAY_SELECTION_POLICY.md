# Selection Policy: Winner-First Recommendations and Parlay Legs

## Product objective

The research engine serves two distinct user decisions:
1. Find likely winners and useful betting suggestions across the slate.
2. Identify bets whose price is attractive enough for straight wagering.

Do not collapse these objectives into one positive-EV filter. A strong likely winner may be useful as a parlay leg even when its standalone moneyline price is unattractive. Conversely, a plus-money underdog may have theoretical value without being a high-probability winner.

## Required output tiers

Every game with adequate data should receive a usable opinion, including an explicit pass where evidence is inadequate. Never silently suppress a candidate only because it fails a straight-bet EV threshold.

For each candidate, expose:
- Win probability estimate and uncertainty range.
- Market-implied probability and current price.
- Projected spread/total and model-market difference where relevant.
- Straight-bet assessment: playable / price-sensitive / no straight bet.
- Parlay-leg assessment: strong / conditional / avoid.
- Confidence tier and concise reasons.
- Main counterargument and data-quality flags.

Maintain separate rankings:
1. **Most likely winners** — rank by calibrated probability of the selected outcome, not by price or EV.
2. **Best straight bets** — rank by estimated edge, price, uncertainty, and robustness.
3. **Best parlay legs** — rank by probability and reliability, with price displayed but not used as a hard eligibility cutoff.
4. **Value underdogs / totals** — retain as a separate list; do not confuse these with likely winners.

## No cheap-price veto for parlay candidates

A candidate must not be removed from the parlay-leg list merely because its moneyline price is short or its standalone expected value is below the straight-bet threshold.

Price still matters:
- Show the exact payout and implied probability.
- Flag when the price is materially worse than the model's fair price.
- Do not call an expensive favorite a value bet.
- Do not describe a low-payout leg as safe or guaranteed.
- Evaluate the combined parlay price and joint probability rather than multiplying probabilities as if correlated legs were independent.

## Straight-bet eligibility

Straight-bet recommendations remain price-sensitive. Require a calibrated probability estimate, a current executable quote, sufficient data quality, and a conservative uncertainty-aware edge. If those conditions fail, label it as a lean or no straight bet, but it can remain a likely winner or parlay candidate.

## Parlay evaluation

For every proposed combination:
- Estimate joint probability with a dependence-aware method when possible.
- Identify same-game and cross-game correlation.
- Compare joint probability to the offered combined odds and break-even probability.
- Display payout, fair odds, and uncertainty.
- Do not claim positive EV when joint probability or correlation is unvalidated.
- Rank combinations separately from individual legs.
- Do not automatically pair the top two win-probability selections if correlation or price makes the combination poor.

## Backtest requirements

Backtest the distinct objectives separately:
- Winner-prediction accuracy and log loss by probability band.
- Straight-bet ATS, totals, moneyline hit rate, ROI, CLV, and price sensitivity.
- Parlay-leg hit rate by confidence tier and odds band.
- Parlay combinations by leg count, joint hit rate, payout, correlation class, and realized ROI.
- Compare winner-first and EV-first ranking strategies on identical chronological holdout slates.

Use only pregame snapshots available at the decision time. Include vig, pushes, actual available prices, and missing-data exclusions. Use chronological walk-forward validation and uncertainty intervals. Never tune thresholds on the final holdout sample.

## Recommendation presentation

Do not force a maximum number of suggestions merely to reduce volume. Show the full ranked candidate pool, clearly separating:
- Official straight bets.
- Strong likely winners / parlay legs.
- Secondary candidates.
- Leans and passes.

The official straight-bet card can remain selective, but the research output must preserve useful winner and parlay suggestions. A no-bet decision for straight wagering must not erase a useful parlay-leg opinion.

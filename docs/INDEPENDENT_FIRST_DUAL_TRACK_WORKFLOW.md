# Independent-First Dual-Track NCAA Betting Workflow

## Non-negotiable sequence

The independent handicap must be completed and locked **before anyone opens, reads, summarizes, or discusses the GitHub model's candidate rankings or recommendations for that slate**.

This is an information-ordering requirement, not merely a label. A handicap cannot be called blind if the analyst has already seen the model card, candidate pool, model projections, or another summary of its picks.

The user's original professional NCAA betting prompt is the protected Track A standard. Reuse it verbatim. Do not rewrite it to imitate V1, V2, V3, candidate rankings, model probabilities, or recent model output. This document defines orchestration only; it does not replace or modify that original prompt.

## Isolation procedure

Use two separate analysis contexts or sessions:

1. **Track A context:** provide only the slate date, the original prompt verbatim, and independently sourced schedule, matchup, availability, market, and price information. Do not provide repository candidate lists, model projections, decision-ledger rows, V1/V2/V3 rankings, prior model recommendations for that slate, or a summary of them.
2. Finish Track A and save a timestamped, immutable copy of its complete output before opening Track B material. Record the slate date, analysis completion time, source timestamps, exact book/market/side/line/price, playable limit, and whether each item is an official candidate, B-tier, likely winner/parlay-only, research lean, or pass.
3. **Track B context:** only after Track A is locked, retrieve the newest completed production workflow artifact for the same slate. Extract the model output without changing, filtering away, or editorializing its original categories.
4. **Track C:** compare the two locked outputs. Do not revise either original card. If new information arrives, append a separately timestamped update and preserve the original snapshots.

If separate contexts are not available, do not claim a genuinely blind Track A after model outputs have already been viewed. State that independence was compromised and defer the blind comparison to a clean Track A session. Never conceal this limitation.

## Track A — Original independent handicap (first)

Run the user's original professional betting-analysis prompt unchanged, independently of the model outputs.

Research the complete NCAA Division I men's slate, not only games with model projections or sportsbook quotes. Verify schedule, tip, venue, home/away/neutral status, tournament/event context, postponements, cancellations, reschedules, and non-D-I opponents. Reconcile primary schedule sources and show every unresolved discrepancy.

For every matchup, independently investigate:

- Team strength, adjusted offense/defense, tempo, Four Factors, shot profile, rebounding, turnovers, foul/free-throw profile, opponent-adjusted recent form, and relevant current-season comparable opponents.
- Player availability, rotation roles, expected minutes only when supported, replacement depth, and the basketball impact of confirmed or credible absences. An empty injury feed is unknown, not an all-clear.
- Rest, travel, venue, altitude, local tip time, schedule compression, and coaching/tactical interactions. Do not invent travel itineraries, motivation, or tactical tendencies.
- Full-game spreads, moneylines and totals; first-half markets; alternate lines when available; exact sportsbook, side, line, price, odds format, and quote timestamp.
- Opening/current movement, book dispersion, and ticket/money splits only where timestamped and sourced. Aggregate money-share divergence is not proof of sharp or professional action.

Build independent score, margin, total, and market-specific opinions. Explain the mechanism behind each position, strongest countercase, uncertainty, and invalidation condition. Do not simply repeat rankings, records, consensus projections, or market prices.

Keep the following categories separate:

1. Independent likely winners (probability-first; not automatically value bets).
2. Independent straight-bet candidates (price-sensitive spreads, totals, moneylines and first-half bets).
3. B-tier / secondary research candidates (0 official units unless the user separately confirms placement).
4. Parlay-only ideas, kept distinct from straight bets and not described as guaranteed.
5. Passes and games with insufficient evidence.

No target number of picks exists. An empty official card is valid. For every actionable candidate state the exact verified price, maximum playable price/line, confidence and reason, stake suggestion only if justified, countercase, and invalidation condition. If the price is missing or stale, mark REPRICE REQUIRED rather than inventing an executable wager.

Lock Track A before proceeding. Save its exact output and timestamp. Do not silently edit it after seeing Track B.

## Track B — Latest production model output (second)

Retrieve the newest **completed production data-collection run** for the exact slate. Do not substitute a later push-triggered quality-only run whose production job was skipped. Record workflow run number/ID, event, conclusion, artifact name, generation time, slate date, and source timestamps.

Use the complete artifact package, including when available:

- `daily_report.md`
- `candidate_pool.csv`
- `decision_ledger.csv`
- `projections.csv` and `model_comparison.csv`
- `investigative_research.csv`
- market history, market quality, schedule/odds reconciliation, and coverage audits
- historical selection backtests, chronological validation, calibration, CLV, and recommendation-performance outputs

Reproduce the model's actual outputs faithfully and keep versions separate:

- V1: protected production baseline.
- V2: shadow/experimental version unless explicitly promoted through documented release gates.
- V3 and hybrids: separate experimental/shadow versions unless explicitly promoted.

Do not blend versions into a fictitious consensus.

Show distinct candidate purposes and market families: likely winners, parlay-leg candidates, straight-bet research candidates, underdogs, full-game spreads, full-game totals, moneylines, first-half markets, and alternate markets where available. Preserve exact game, market, period, side, line, book, odds, odds format, quote timestamp, model version, model probability, probability status, break-even probability, raw EV, freshness, classification, and exclusion flags.

A candidate row is a research signal, not automatically a recommendation. Do not call uncalibrated probabilities true probabilities or raw EV verified betting edge. Keep extreme-price moneylines visible as likely winners if the model lists them, but do not treat them as straight-bet value. Keep negative/unknown-EV rows visible when they are part of the model's own ranking. Never invent a missing price or market.

Report coverage explicitly: scheduled games, games with projections, games with odds, unmatched events, markets/periods missing, stale quotes, and games excluded from model coverage. Separate the D-I schedule denominator from non-D-I opponents.

## Track C — Reconciliation (only after both tracks are locked)

Compare every Track A and Track B selection. Match by canonical game identity and exact market, period, side, line, book and price. Same-team positions at materially different lines are directional agreement, not exact agreement.

Use these classifications:

- **EXACT AGREEMENT:** same game, market, period, side and line; compare price differences.
- **DIRECTIONAL AGREEMENT:** same side/direction but different line or price.
- **SAME GAME / DIFFERENT MARKET:** e.g. one likes moneyline while the other prefers spread, total, or first half.
- **DISAGREEMENT:** opposite side, over/under, or materially conflicting projected outcome.
- **INDEPENDENT-ONLY:** Track A found it; Track B did not.
- **MODEL-ONLY:** Track B found it; Track A did not.
- **BOTH PASS:** neither selected it.
- **NOT COMPARABLE / DATA GAP:** identity, market, line, price or timestamp cannot be reconciled.

For every model candidate explicitly record whether Track A agrees, partially agrees, disagrees, passes, or has no opinion. For every independent candidate explicitly record whether the model surfaced it. Do not silently omit any model or independent selection.

Investigate disagreements through:
- schedule/game identity or home/away orientation;
- missing, stale, or mismatched market data and price;
- model version or projection differences;
- injuries, player roles, matchup style, tempo, tactical assumptions, travel, venue or rest;
- probability calibration, selection threshold, or candidate classification;
- model coverage gaps or the independent analyst's evidence gap.

Agreement is corroboration, not proof. The two tracks may share schedule, odds, ratings, or public injury sources; disclose shared inputs. Do not describe them as statistically independent unless data and methods are demonstrably independent. Do not raise confidence or stake mechanically because they agree.

## Historical evaluation and scorekeeping

Maintain separate, append-only results for:

- Track A original independent recommendations.
- Track B V1 recommendations/signals.
- Track B V2 recommendations/signals.
- Track B V3 and hybrid recommendations/signals.
- Exact-agreement selections.
- Independent-only selections.
- Model-only selections.

Separate spreads, totals, moneylines, first-half markets, likely-winner/parlay-only items, and straight bets. Do not combine them into one flattering win rate.

For each eligible recommendation, retain the pregame timestamp, exact book/line/price, market/period/side, slate date, model version or Track A identifier, recommendation purpose, confidence, official/B-tier/pass class, settlement, closing line when verifiable, CLV, stake, and net units. Distinguish assistant recommendations from user-placed tickets. B-tier is 0u unless the user confirms it was placed. Count parlays as one ticket, not one wager per leg.

Report sample size, wins/losses/pushes, win rate with uncertainty, net units/ROI only when stake and odds are known, CLV coverage, and missing-data rates. Use chronological holdouts and date-clustered uncertainty. A result is not validated merely because its point estimate is high.

The current historical selection archive must be treated conservatively. If the 60-minute quote-freshness cohort has fewer than 100 bets across at least 10 dates, or the chronological holdout has insufficient training/holdout dates, label it INSUFFICIENT_SAMPLE. Wider 120/180-minute quote windows are sensitivity diagnostics, not proof that stale prices were executable. Never promote a threshold from in-sample results alone.

## Required final deliverable

1. **Slate and data integrity:** slate date, canonical D-I game count, reconciliation, production run and artifact timestamps, coverage gaps, price freshness.
2. **Track A — locked independent card:** original-prompt picks, independent theses, confidence, countercases, exact prices and playable limits.
3. **Track B — model card:** V1/V2/V3 categories and rankings, exact market/price, probability status, raw EV and coverage limitations.
4. **Track C — comparison:** every pick from both tracks classified, with reasons for agreement/disagreement and shared data disclosures.
5. **Final action card:** strongest overall straight bets, likely winners/parlay-only candidates, independent-only candidates, model-only candidates, B-tier, and passes kept separate.
6. **Performance record:** separate track and overlap metrics with sample sizes, ROI/CLV coverage, and explicit insufficiency flags.

The goal is to find the best priced betting opportunities across the full slate—not the most picks, the highest raw model probability, or a favorite at an unbettable price. The independent handicap is the benchmark; the production model is an experimental comparison, not its source of truth.

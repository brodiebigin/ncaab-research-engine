# Market quality intelligence

The market-quality layer evaluates the quality of the odds sample before treating a quoted price as actionable.

## Current diagnostics
- Latest quote per sportsbook within each game / period / market / side.
- Observed book count and median line / line range.
- Best available decimal price only among books quoting the identical line and side; prices at different spreads/totals are not treated as directly comparable.
- Raw implied-probability dispersion only among quotes at the identical line and side.
- Raw implied-probability dispersion (not de-vigged and not a true fair probability).
- Quote age and explicit missing/future/stale timestamp flags.
- Timestamp provenance: provider-supplied capture time versus engine-observation time. Engine-observation time may establish when the engine last saw a quote, but must never be presented as a sportsbook/provider capture timestamp.
- Outlier line flags (1.0 point spread; 1.5 points full-game total; 1.0 point team total).
- Low book coverage and interpretation caveats.

## Guardrails
- A single-provider sample is never described as market-wide consensus.
- Best price is only best among captured rows, not all sportsbooks.
- Missing timestamps are unknown, not fresh. When a provider timestamp is absent but the engine has a recorded observation time, freshness is labeled as engine-observation-based; it does not establish when the sportsbook generated the quote.
- Large price differences are not labeled sharp action, steam, reverse line movement, or whale money.
- No line movement is inferred from cross-sectional quotes; movement requires sequential timestamped observations for the same book and market.
- Spread/total line conventions must be normalized by the upstream collector before comparing prices. This layer does not infer a side-specific line from an undocumented convention.
- These diagnostics do not alter V1/V2 projections, weights, or eligibility by themselves.

## Sequential movement evidence
The existing market-history collector now records same-book line changes, odds changes only when both snapshots use the same odds format, elapsed engine-observation time, and whether provider capture timestamps were available on both snapshots. If provider timestamps are missing, the report labels the interval as engine-observation-only. These are measured snapshot deltas, not opening-to-current movement, verified steam, sharp action, or causal evidence.

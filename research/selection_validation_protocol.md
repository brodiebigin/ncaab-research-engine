# Historical NCAAB selection validation protocol

## Primary selection rules

The production selection backtest evaluates:
- Top 5, top 10, and top 20 selections per slate.
- Model-probability thresholds of 70%, 75%, and 80%.
- Independent all-market, market-specific, and market/decimal-price-band pools.
- At most one selection per game inside each selection pool.
- The most widely quoted exact line, then the best recorded executable decimal price at that line.
- Full-game moneyline, spread, game total, and team totals. First-half markets remain excluded until verified half-time results are available.

The 60-minute pre-tip quote window remains the primary executable-price standard. Separate 120- and 180-minute cohorts are reported only as freshness sensitivity diagnostics; they do not replace the primary window or establish that older prices were executable.

## Chronological validation

The walk-forward selector chooses each held-out slate's rule using only earlier settled slate dates. It reports training and holdout volume, win rate, flat-stake ROI, Wilson reference intervals, and date-block uncertainty. The minimum interpretation threshold remains 100 bets across 10 dates. Insufficient history is reported as insufficient; it is not fixed by lowering the sample threshold after seeing results.

## Market and result matching

The archive audit uses:
- Historical archive snapshot time for backfilled quotes.
- Live observation time for live archive rows.
- Provider quote-update time only as a final timestamp fallback.

The market-to-result audit uses the full settled schedule history, not only games with model projections. It reports stable-ID matches, unique date/team fallbacks, ambiguous fallbacks, ID/team mismatches, unmatched quote games, invalid historical timestamps, and settled games without a pregame quote by market.

## Model promotion

V2/V3 or calibration changes remain experimental until they demonstrate a genuine out-of-sample improvement over V1 and the market on identical settled games. A change must improve the relevant prediction or betting metric with adequate sample size and chronological/date-block uncertainty; a small-sample accuracy spike or an in-sample improvement is not sufficient.

## Historical archive expansion and free-only constraint

The project is operated under a strict $0 incremental-spend policy. The historical market backfill workflow is dry-run only; do not enable paid execution, request paid historical odds, or use a credit ceiling. TheRundown is used only as a free current/pre-match fallback and is not treated as a historical archive. Free daily snapshots can expand the sample prospectively as the season progresses, subject to provider quotas and capture coverage.

Backfilled or newly captured odds expand market-only coverage and market benchmarks. They do not create historical V1/V2/V3 predictions. Model-based historical selections must use genuinely archived pregame model probabilities or a separately validated chronological reconstruction; odds-only rows must never be counted as model picks. Never label reconstructed prices or post-tip quotes as executable pregame prices.

# Historical market snapshot backfill

## Scope

The backfill retrieves The Odds API historical **featured full-game markets**:
- Moneyline (API key `h2h`)
- Spread (API key `spreads`)
- Total (API key `totals`)

It does not request alternate lines, first-half markets, team totals, or player props. Those require per-event historical endpoints and can be substantially more expensive.

Historical odds are available only on paid The Odds API usage plans. The historical featured-odds endpoint is documented at https://the-odds-api.com/historical-odds-data/. Its maximum estimated request cost is 10 credits per requested market per region per timestamp. Empty snapshots may cost less, so the backfill uses a conservative upper-bound estimate.

## Cost control

For a dry-run estimate using the backtest's 60-minute quote-freshness target, run `python -m collectors.historical_the_odds_api --start-date YYYY-MM-DD --end-date YYYY-MM-DD --snapshot-hours-et 10,11,12,13,14,15,16,17,18,19,20,21,22 --max-credits 3900`. Dry-run is the default and makes no API calls.

Add `--execute` only after reviewing the estimated credit total. Execution is refused before any request if the estimated maximum exceeds `--max-credits`. The API key is read only from `THE_ODDS_API_KEY`; it is never written to reports or logs.

The manual GitHub Actions workflow `Historical NCAAB Market Backfill` is now restricted to dry-run estimates only: it does not pass an API key, cannot enable `--execute`, and cannot commit or retrieve paid historical quotes. The Python collector retains its paid execution option for code-level testing, but it must not be invoked with `--execute` under the free-only project policy.

The default schedule takes 13 hourly snapshots per Eastern date, from 10:00 through 22:00. With three featured markets in one region, the conservative maximum is 390 credits per date and 3,900 credits for ten dates. Users can choose fewer snapshot hours to fit a smaller explicit budget, but fewer observations may not satisfy the backtest's 60-minute freshness requirement. Run dry-run first and approve the credit ceiling before enabling execution.

## Timestamp and matching safeguards

- Use the historical API's returned snapshot timestamp and bookmaker market `last_update`; never substitute the time the backfill script ran.
- Retain only quotes whose bookmaker timestamp and archived snapshot timestamp are strictly before the event tip.
- Exclude rows with missing provider timestamps rather than inventing freshness.
- Preserve each distinct historical snapshot; deduplicate exact replays without collapsing different capture times.
- The existing market-history coverage and snapshot-depth audits match events by Eastern date and unordered team names, and report games/markets with no captured pregame quote.

## Important evaluation limitation

Adding old sportsbook quotes expands the **market archive**, not automatically the model prediction archive. The current model-based bet-selection backtest still requires a contemporaneous, strictly pregame model probability for the same game and market. Do not treat newly backfilled odds-only games as V1/V2 model selections.

The next evaluation step after backfill is to reconcile the historical quote rows to archived schedules and verified final results, then report:
1. market-only favorite/price selection accuracy by market and price;
2. model-versus-market comparisons only on identical games with valid as-of model probabilities;
3. top-5, top-10, top-20, and probability-threshold selection cohorts with coverage and date-block uncertainty;
4. chronological holdout results on dates not used to select thresholds.

No backfilled row may be presented as a closing line unless its timestamp and definition independently establish that it is the true close.

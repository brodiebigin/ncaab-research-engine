# Historical NCAAB Market Snapshot Backfill

## Why hourly snapshots are the default

The selection backtest accepts only quotes captured strictly before tip and no more than 60 minutes before tip. Sparse snapshots (for example, 11:00, 17:00, and 21:00 ET) systematically miss many games under that freshness rule. The default schedule is therefore hourly from 10:00 through 22:00 ET.

The historical The Odds API backfill currently supports featured full-game markets only: moneyline (h2h), spreads, and totals. It does not backfill team totals or first-half markets.

## Credit estimate

The current estimate is 10 credits per market, region, and requested snapshot.

- 13 hourly snapshots per slate date
- 3 markets (h2h, spreads, totals)
- 1 region (US)
- 390 credits per date
- 10 slate dates = 3,900 estimated credits

The workflow has a hard credit ceiling and defaults to dry run. No paid historical requests occur unless the operator explicitly enables execute.

## Suggested first expansion

To grow the selection sample beyond the current five snapshot dates, a useful initial batch is:

- Start date: 2026-11-27
- End date: 2026-12-06
- Snapshot hours ET: 10,11,12,13,14,15,16,17,18,19,20,21,22
- Maximum credits: 3900
- Execute: leave unchecked for the first run to verify the manifest and estimate; enable only after reviewing and approving the cost

This range is a 10-date batch. It should materially improve historical coverage, but actual retained games depend on the provider's archived events, snapshot availability, and strict pre-tip timestamps.

## Run instructions

1. Open Actions → Historical NCAAB Market Backfill on the main branch.
2. Enter the date range and hourly snapshot schedule above.
3. Run once with Execute unchecked. Confirm the manifest reports the expected snapshot count and estimated credit ceiling.
4. Review the manifest and approve the paid credit use before rerunning with Execute checked.
5. After the backfill commits, run Daily NCAAB Research on main with run_daily enabled to regenerate matching, coverage, selection, and chronological walk-forward reports.

Do not relax the 60-minute quote freshness filter just to inflate the sample. Report actual market coverage and unmatched games rather than treating missing snapshots as losses or silently excluding them.

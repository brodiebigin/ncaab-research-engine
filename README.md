# NCAAB Research Engine

Automated research pipeline for NCAA Division I men's basketball.

## What it collects
- NCAA.com D-I men's schedule via the public NCAA API proxy (best-effort; cross-check completeness).
- Bart Torvik season CSVs for adjusted offense, adjusted defense, adjusted tempo and ratings (no API key).
- HoopsAPI odds for NCAA men's basketball (free tier: 10 requests/day; API key required).
- Playbook API public betting splits (free tier: 500 requests/month; API key required).
- Optional Playbook actual large-wager records (Starter plan and above; not included in free plan).

## What it calculates
- Baseline expected score, margin, total and tempo using adjusted efficiency and tempo.
- Full-game and first-half spread/total EV estimates where odds are available.
- Break-even probability, model probability, edge and EV per unit.
- Snapshot-to-snapshot line changes.
- Public money-share vs ticket-share divergences, separately from actual large-wager records.
- Separate official, B-tier, whale-signal, user-bet and performance trackers.

## Important limitations
The starter model is intentionally research-only. It is not yet backtested or probability-calibrated, does not include a validated player availability feed, and must not issue official bets from raw estimates. Public split divergence is not the same as a confirmed whale wager. True individual large-wager records require the paid Playbook Starter endpoint.

## GitHub Actions setup
Add these repository Actions secrets:
- HOOPSAPI_API_KEY — from https://hoopsapi.com/sign-up
- PLAYBOOK_API_KEY — from https://playbook-api.com (optional; needed for public splits)
- PLAYBOOK_LARGE_WAGERS_ENABLED — set to true only if the account has Starter access
- WHALE_MIN_USD — optional threshold, default 1000

Never paste keys into source files, commit history, or chat. Add them under Settings → Secrets and variables → Actions.

## Run
    pip install -r requirements.txt
    python -m app.daily
    python -m unittest discover -s tests

Reports are written to reports/generated/daily_report.md. Missing provider keys result in explicit missing-feed status rather than invented data.

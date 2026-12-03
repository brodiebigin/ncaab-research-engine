# NCAAB Research Engine

Automated NCAA Division I men's basketball research pipeline designed to stay on free tiers.

## Free-tier data
- NCAA D-I schedule/scores via the public NCAA API proxy (best-effort; verify slate completeness).
- Bart Torvik public season ratings CSV (adjusted offense, defense, tempo and rank).
- HoopsAPI odds using its free tier (API key required; currently documented allowance: 10 requests/day).
- Playbook aggregate betting splits using its free tier (API key required; currently documented allowance: 500 requests/month).

No paid large-wager endpoint, individual whale-ticket feed, or paid data plan is used or enabled. The split report only compares aggregate ticket share with aggregate money share. A money/ticket divergence is not proof of a sharp bettor or an individual large wager.

## What it calculates
- Baseline expected score, margin, total and tempo from adjusted efficiency and tempo.
- Full-game and first-half spread/total EV estimates where available.
- Break-even probability, model probability, edge and EV per unit.
- Snapshot-to-snapshot line changes.
- Aggregate money-share vs ticket-share divergences.
- Separate official, B-tier and user-placed bet trackers with score-based settlement.

## Important limitations
The starter model is not yet backtested or probability-calibrated and does not include a validated player availability feed. It must not issue official bets from raw estimates. Schedule and odds coverage may differ; reports must expose missing data. Movement is only measured between the engine's own snapshots, not a verified opening-line history.

## Optional free-tier API keys
Add these as repository Actions secrets only if you choose to use those providers:
- HOOPSAPI_API_KEY — from https://hoopsapi.com/sign-up
- PLAYBOOK_API_KEY — from https://playbook-api.com

Do not enter billing details or upgrade plans for this project. If either provider's free tier asks for payment or a paid plan, leave that key unset; the pipeline will show the feed as unavailable rather than use paid data.

Never paste keys into source files, commit history, or chat. Add them under Settings → Secrets and variables → Actions.

## Run
    pip install -r requirements.txt
    python -m app.daily
    python -m unittest discover -s tests

Reports are written to reports/generated/daily_report.md.

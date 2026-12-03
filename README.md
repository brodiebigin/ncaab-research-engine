# NCAAB Research Engine

Automated NCAA Division I men's basketball research pipeline.

## Free-tier data sources
- NCAA.com daily D-I men's scoreboard through the public NCAA API proxy.
- ESPN public men's college basketball scoreboard as an independent schedule/results cross-check; partial secondary feeds are not allowed to expand the canonical slate.
- Bart Torvik season ratings CSV: adjusted offense, adjusted defense, adjusted tempo and team ratings; no key required.
- HoopsAPI NCAA odds: free tier advertises 10 requests/day; API key required.
- Playbook API aggregate betting splits: free tier advertises 500 requests/month; API key required.
- No paid individual large-wager feed is used. Aggregate money-share divergence is not a verified whale ticket.

## Outputs
- Independent baseline score, margin, total and tempo projections.
- Full-game and first-half spread/total evaluation where prices exist.
- Model probability, break-even probability, estimated edge and EV per unit.
- Snapshot-to-snapshot line movement (not opener-to-current history).
- NCAA-vs-ESPN schedule reconciliation, schedule-vs-odds coverage, team-rating coverage and missing-game reports.
- Persistent prior-day results archive, wager settlement, and first-projection-per-game out-of-sample backtest.
- A separate experimental efficiency-interaction model, compared against the original baseline rather than silently replacing it.
- ESPN public injury endpoint output when available; its coverage is sparse and an empty feed is not confirmation of player availability.
- Aggregate ticket-share vs money-share divergence watch.
- Separate official, B-tier, user-placed, whale-signal and performance ledgers.
- Automatic grading when final scores are supplied by the NCAA scoreboard.

## Important limits
The initial model is a research baseline, not yet calibrated or backtested. It does not have a comprehensive, verified NCAAB injury feed. The ESPN public endpoint is sparse. It must not issue official bets or be treated as a proven positive-EV model until out-of-sample calibration, historical backtesting, market freshness checks and player-availability validation are added. Missing inputs are reported, never guessed. Public split divergence is not proof of professional or large-wager activity.

## GitHub Actions secrets
Add these two free API keys as repository Actions secrets:
- HOOPSAPI_API_KEY — https://hoopsapi.com/sign-up
- PLAYBOOK_API_KEY — https://playbook-api.com (optional, for aggregate betting splits)

Never paste API keys into source files, commit history or chat. Add them at:
https://github.com/brodiebigin/ncaab-research-engine/settings/secrets/actions

## Run
    pip install -r requirements.txt
    python -m app.daily
    python -m unittest discover -s tests

Daily report: reports/generated/daily_report.md

# NCAAB Research Engine

Automated NCAA Division I men's basketball research pipeline.

## Free-tier data sources
- NCAA.com daily D-I men's scoreboard through the public NCAA API proxy.
- Bart Torvik season ratings CSV: adjusted offense, adjusted defense, adjusted tempo and team ratings; no key required.
- HoopsAPI NCAA odds: free tier advertises 10 requests/day; API key required.
- Playbook API aggregate betting splits: free tier advertises 500 requests/month; API key required.
- No paid individual large-wager feed is used. Aggregate money-share divergence is not a verified whale ticket.

## Outputs
- Independent baseline score, margin, total and tempo projections.
- Full-game and first-half spread/total evaluation where prices exist.
- Model probability, break-even probability, estimated edge and EV per unit.
- Snapshot-to-snapshot line movement (not opener-to-current history).
- Aggregate ticket-share vs money-share divergence watch.
- Separate official, B-tier, user-placed, whale-signal and performance ledgers.
- Automatic grading when final scores are supplied by the NCAA scoreboard.

## Important limits
The initial model is a research baseline, not yet calibrated or backtested. It does not have a verified NCAAB injury feed. It must not issue official bets or be treated as a proven positive-EV model until out-of-sample calibration, historical backtesting, market freshness checks and player-availability validation are added. Missing inputs are reported, never guessed. Public split divergence is not proof of professional or large-wager activity.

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

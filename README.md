# NCAAB Research Engine

A reproducible research pipeline for NCAA Division I men's basketball.

## Principles
- Never fabricate schedules, odds, injuries, betting splits, market movement, or sharp-money signals.
- Separate verified market data from model estimates and unavailable data.
- Produce official picks, B-tier leans, passes, and a separate market/whale-signal watchlist.
- Track recommendations separately from user-placed wagers.
- Treat missing or stale data as a reason to downgrade confidence or pass.

## Status
Initial repository scaffold. Data providers, API credentials, and scheduled collection must be configured before live reports can be considered actionable.

## Run locally
```bash
python -m pip install -r requirements.txt
python -m app.daily
```

## Configuration
Store API credentials in environment variables or GitHub Actions secrets. Never commit secrets.

# NCAA Division I Men's Basketball — Research Report

Generated: 2026-12-03 18:46 UTC

> Research output only. This baseline is not yet calibrated or backtested; do not treat model EV as a verified edge.

## Data health
| feed                      | status      |   rows | detail                                                                                                                                           |
|:--------------------------|:------------|-------:|:-------------------------------------------------------------------------------------------------------------------------------------------------|
| Bart Torvik ratings       | CACHED      |    365 | Live request blocked (403 Client Error: Forbidden for url: https://barttorvik.com/2027_team_results.csv); using same-season cache aged 0.1 hours |
| NCAA D-I schedule         | OK          |     29 | NCAA.com daily scoreboard; cross-check against sportsbook odds coverage                                                                          |
| HoopsAPI odds             | MISSING KEY |      0 | Free-tier key required; 10 requests/day                                                                                                          |
| Playbook aggregate splits | MISSING KEY |      0 | Optional free-tier API key not configured                                                                                                        |
| Tracker settlement        | OK          |      0 | Only settled picks with verified final scores; B-tier remains 0u unless marked placed_by_user                                                    |

## Full-slate coverage
- Games with ratings-based projections: 18
- Games returned by odds provider: 0
- Normalized sportsbook price rows: 0

## Independent matchup projections
| home_team         | away_team        |   projected_home |   projected_away |   projected_margin_home |   projected_total |   projected_pace |   home_rank |   away_rank | model                                       | uncertainty_note                                                      |   game_id | date       | tip_time    |
|:------------------|:-----------------|-----------------:|-----------------:|------------------------:|------------------:|-----------------:|------------:|------------:|:--------------------------------------------|:----------------------------------------------------------------------|----------:|:-----------|:------------|
| Indiana           | Western Ill.     |            81.39 |            65.3  |                   16.09 |            146.68 |            67.61 |          20 |         349 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6652737 | 12/03/2026 | 6:00 PM ET  |
| Vermont           | Princeton        |            72.59 |            72.22 |                    0.36 |            144.81 |            64.98 |         235 |         151 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6653516 | 12/03/2026 | 6:00 PM ET  |
| VCU               | Coppin St.       |            79.62 |            66.48 |                   13.14 |            146.11 |            67.63 |          65 |         351 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6649063 | 12/03/2026 | 7:00 PM ET  |
| Elon              | James Madison    |            74.52 |            75.14 |                   -0.62 |            149.66 |            67.75 |         216 |         121 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6649754 | 12/03/2026 | 7:00 PM ET  |
| North Florida     | South Dakota     |            81    |            78.36 |                    2.64 |            159.36 |            72.24 |         293 |         294 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6651992 | 12/03/2026 | 7:00 PM ET  |
| Le Moyne          | Binghamton       |            75.38 |            73.7  |                    1.69 |            149.08 |            67.5  |         328 |         315 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6653995 | 12/03/2026 | 7:00 PM ET  |
| Green Bay         | NIU              |            75.99 |            74.01 |                    1.98 |            149.99 |            66.03 |         230 |         201 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6655481 | 12/03/2026 | 7:30 PM ET  |
| Milwaukee         | Wright St.       |            74.15 |            75.83 |                   -1.68 |            149.97 |            67.94 |         213 |         106 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6651782 | 12/03/2026 | 8:00 PM ET  |
| Arkansas St.      | Missouri St.     |            79.78 |            74.31 |                    5.48 |            154.09 |            70.46 |         165 |         282 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6654313 | 12/03/2026 | 8:00 PM ET  |
| North Dakota St.  | UC Davis         |            74.92 |            72.46 |                    2.46 |            147.38 |            67.73 |         237 |         238 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6655275 | 12/03/2026 | 8:00 PM ET  |
| Northern Ariz.    | Montana          |            74.49 |            71.95 |                    2.55 |            146.44 |            66.11 |         249 |         257 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6655332 | 12/03/2026 | 8:00 PM ET  |
| Southern Utah     | Idaho St.        |            77.03 |            73.85 |                    3.18 |            150.88 |            68.3  |         258 |         290 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6650162 | 12/03/2026 | 8:30 PM ET  |
| Utah Tech         | Weber St.        |            79.17 |            75.15 |                    4.02 |            154.31 |            70.1  |         273 |         319 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6652431 | 12/03/2026 | 9:00 PM ET  |
| CSU Bakersfield   | UC Santa Barbara |            72.98 |            78.34 |                   -5.36 |            151.32 |            68.67 |         285 |          71 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6653695 | 12/03/2026 | 9:30 PM ET  |
| Cal St. Fullerton | Sacramento St.   |            80.62 |            77.58 |                    3.04 |            158.21 |            72.08 |         162 |         179 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6649129 | 12/03/2026 | 10:00 PM ET |
| CSUN              | Cal Poly         |            81.7  |            79.55 |                    2.15 |            161.25 |            72.75 |         204 |         187 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6651754 | 12/03/2026 | 10:00 PM ET |
| Long Beach St.    | Utah Valley      |            74.97 |            76.28 |                   -1.31 |            151.24 |            68.14 |         263 |         135 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6653424 | 12/03/2026 | 10:00 PM ET |
| UC Irvine         | UC Riverside     |            77.48 |            69.95 |                    7.53 |            147.43 |            70.18 |         105 |         240 | Torvik adjusted-efficiency matchup baseline | Uncalibrated baseline; no availability or matchup-specific adjustment |   6654401 | 12/03/2026 | 10:00 PM ET |

## Performance tracker (separate buckets)
_No verified rows available._

## Market movement since previous engine snapshot
_No verified rows available._

## Positive-EV research candidates (NOT official picks)
_No verified rows available._

## Other evaluated markets
_No verified rows available._

## Aggregate betting splits
_No verified rows available._

## Money-share divergence watch (aggregate splits only)
_No verified rows available._

## Availability / injuries
No validated NCAAB injury/availability feed is connected. Do not assume players are available; verify before staking.

## Official betting card
**No official recommendations are issued by this uncalibrated starter model.** Candidates require backtesting, price/freshness checks, and availability review first.

## Signal interpretation
- Money share above ticket share is an aggregate divergence, not proof of a professional bettor or large individual wager.
- No paid large-wager or individual whale-ticket endpoint is used by this project.
- Movement here is only the change between engine snapshots, not a true opener-to-current history.
- Missing markets and missing injury reports are never guessed.

# Live player lines: model selection on 2024-25

Fit on 2019-20..2023-24 (85,674 projected player-games, every other minute of play); graded on each 2024-25 projected player's projected final line at every minute of play (19,207 player-games in 1,222 games), each player-game weighing the same. The pregame projection is out of time for every game: the player recipe fit on earlier seasons only.

## Projected final line (mean absolute error)

| Model | Points | Rebounds | Assists |
|---|---:|---:|---:|
| Pregame projection alone | 4.423 | 1.755 | 1.261 |
| So far + pregame rate | 3.598 | 1.433 | 1.000 |
| Ridge | 3.362 | 1.336 | 0.949 |
| **LightGBM (31 leaves)** | 3.263 | 1.293 | 0.928 |
| LightGBM (63 leaves) | 3.263 | 1.294 | 0.929 |

Picked on the mean of each stat's error relative to the better baseline: Ridge 0.938, LightGBM (31 leaves) 0.912, LightGBM (63 leaves) 0.913.

## By minute of the game (points / rebounds / assists)

| Minutes | Pregame projection alone | So far + pregame rate | Ridge | LightGBM (31 leaves) | LightGBM (63 leaves) |
|---|---:|---:|---:|---:|---:|
| 0-12 | 4.99 / 2.00 / 1.47 | 4.74 / 1.89 / 1.38 | 4.73 / 1.89 / 1.38 | 4.67 / 1.86 / 1.37 | 4.68 / 1.87 / 1.37 |
| 12-24 | 4.90 / 1.96 / 1.41 | 4.12 / 1.65 / 1.17 | 4.00 / 1.59 / 1.14 | 3.92 / 1.55 / 1.12 | 3.92 / 1.55 / 1.12 |
| 24-36 | 4.45 / 1.75 / 1.23 | 3.37 / 1.34 / 0.92 | 3.10 / 1.22 / 0.86 | 3.00 / 1.18 / 0.84 | 3.00 / 1.18 / 0.84 |
| 36-48 | 3.39 / 1.32 / 0.94 | 2.20 / 0.87 / 0.54 | 1.66 / 0.66 / 0.44 | 1.50 / 0.60 / 0.40 | 1.50 / 0.59 / 0.40 |
| overtime | 2.62 / 1.09 / 0.76 | 1.65 / 0.65 / 0.35 | 1.20 / 0.53 / 0.32 | 1.07 / 0.45 / 0.26 | 1.05 / 0.44 / 0.25 |

## Ranges: LightGBM (31 leaves)

Quantile models (10% and 90%) of what's left, each range's width scaled to the narrowest that holds 80% on 2023-24 held out (fit on 2019-20..2022-23): pts x0.86, reb x0.70, ast x0.58. Graded at every minute on the ranges rounded as the site shows them; a final line on the edge of its range counts as inside.

| | Points | Rebounds | Assists |
|---|---:|---:|---:|
| Share of 80% ranges holding the final line | 80.3% | 80.7% | 80.5% |

# Live player lines: test on 2025-26

Run once, after selection (LightGBM (31 leaves), picked on 2024-25). Fit on 2019-20..2024-25 (ranges corrected on 2024-25 held out); graded on every 2025-26 projected player's projected final at each minute (19,358 player-games).

## Projected final line (mean absolute error)

| Model | Points | Rebounds | Assists |
|---|---:|---:|---:|
| Pregame projection alone | 4.372 | 1.746 | 1.265 |
| So far + pregame rate | 3.574 | 1.415 | 1.012 |
| **LightGBM (31 leaves)** | 3.233 | 1.281 | 0.936 |

## By minute of the game (points / rebounds / assists)

| Minutes | Pregame projection alone | So far + pregame rate | LightGBM (31 leaves) |
|---|---:|---:|---:|
| 0-12 | 4.92 / 1.98 / 1.47 | 4.67 / 1.87 / 1.39 | 4.62 / 1.85 / 1.37 |
| 12-24 | 4.83 / 1.94 / 1.42 | 4.09 / 1.62 / 1.19 | 3.88 / 1.53 / 1.13 |
| 24-36 | 4.40 / 1.74 / 1.24 | 3.36 / 1.32 / 0.93 | 2.99 / 1.17 / 0.85 |
| 36-48 | 3.37 / 1.34 / 0.94 | 2.21 / 0.86 / 0.55 | 1.48 / 0.59 / 0.40 |
| overtime | 2.80 / 1.13 / 0.68 | 1.69 / 0.69 / 0.32 | 1.07 / 0.46 / 0.25 |

## Ranges

| | Points | Rebounds | Assists |
|---|---:|---:|---:|
| Share of 80% ranges holding the final line | 80.8% | 81.1% | 80.0% |

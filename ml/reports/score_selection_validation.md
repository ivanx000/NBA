# Projected score: model selection

Rolling validation 2019-20..2024-25: each season predicted by a model trained only on the seasons before it (7,059 games). Champion per target = lowest pooled RMSE; the table shows RMSE per season. The test season (2025-26) is not used here.

## Margin (home minus away)

Champion **Anchored**, sigma 13.60 points. Anchored penalty by pooled RMSE: 30: 13.594, 100: 13.594, 300: 13.595, 1000: 13.603, 3000: 13.626, 10000: 13.672, 30000: 13.727; chosen 300. Ridge alpha: 1: 13.685, 10: 13.683, 100: 13.677, 1000: 13.649, 10000: 13.685; chosen 1000.

| Model | 2019-20 | 2020-21 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Pooled MAE | Pooled RMSE | vs baseline | Seasons better |
|---|---|---|---|---|---|---|---|---|---|---|
| Even game | 14.25 | 15.21 | 15.40 | 13.89 | 15.78 | 15.96 | 12.09 | 15.119 | +1.301 | 0/6 |
| Average home edge | 14.10 | 15.26 | 15.32 | 13.67 | 15.64 | 15.88 | 11.92 | 15.015 | +1.196 | 0/6 |
| Elo margin | 13.02 | 14.28 | 14.22 | 12.99 | 14.17 | 14.12 | 10.83 | 13.819 | +0.000 | 0/6 |
| **Anchored** | 12.95 | 14.04 | 14.03 | 12.74 | 13.90 | 13.82 | 10.65 | 13.595 | -0.224 | 6/6 |
| Ridge | 12.92 | 14.18 | 14.18 | 12.70 | 13.97 | 13.83 | 10.69 | 13.649 | -0.169 | 6/6 |
| LightGBM | 13.06 | 14.12 | 14.22 | 12.82 | 13.98 | 13.87 | 10.72 | 13.696 | -0.123 | 4/6 |

## Total points

Champion **Anchored**, sigma 18.74 points. Anchored penalty: 30: 18.799, 100: 18.786, 300: 18.764, 1000: 18.738, 3000: 18.790, 10000: 19.050, 30000: 19.391; chosen 1000. Ridge alpha: 1: 18.972, 10: 18.939, 100: 18.846, 1000: 18.753, 10000: 18.971; chosen 1000.

| Model | 2019-20 | 2020-21 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Pooled MAE | Pooled RMSE | vs baseline | Seasons better |
|---|---|---|---|---|---|---|---|---|---|---|
| League scoring level | 20.26 | 19.97 | 19.76 | 19.44 | 20.10 | 19.77 | 15.75 | 19.875 | +0.000 | 0/6 |
| Last season's mean | 20.41 | 19.86 | 20.21 | 21.12 | 20.29 | 19.80 | 16.07 | 20.291 | +0.417 | 1/6 |
| **Anchored** | 19.29 | 18.66 | 18.59 | 18.92 | 18.81 | 18.21 | 14.85 | 18.738 | -1.137 | 6/6 |
| Ridge | 19.32 | 18.79 | 18.63 | 18.73 | 18.86 | 18.25 | 14.87 | 18.753 | -1.122 | 6/6 |
| LightGBM | 19.47 | 18.85 | 18.70 | 18.89 | 19.00 | 18.33 | 14.95 | 18.864 | -1.011 | 6/6 |

## Checks

- 80% range coverage (out of time): margin 81.2%, total 80.1%.
- Each team's points: MAE 9.21 (Elo margin + league level: 9.62).
- The margin's implied win chance, Phi(margin / sigma): log loss 0.6192 (Elo margin 0.6297; the win model, uncalibrated, 0.6186). Picks right: margin 66.0%, win model 66.0%.
- Favorite differs from the win model's in 3.6% of games; 12.9% of margins are under 1 point (shown as Even), and outside those the favorite differs in 0.3%. Correlation with the win model's log-odds 0.993.

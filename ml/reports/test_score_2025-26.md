# Projected score: test 2025-26 (run once)

Every candidate refit on 2015-16..2024-25 (11,979 games) with the settings chosen on rolling validation, then scored once on every 2025-26 regular-season game (1,230). Nothing was chosen or tuned on these numbers.

## Margin

| Model | MAE | RMSE | Bias |
|---|---|---|---|
| Even game | 13.27 | 16.498 | -1.71 |
| Average home edge | 13.10 | 16.416 | +0.48 |
| Elo margin | 11.42 | 14.596 | -0.28 |
| **Anchored** | 11.12 | 14.260 | -0.15 |
| Ridge | 11.16 | 14.324 | +0.64 |
| LightGBM | 11.26 | 14.417 | +0.59 |

RMSE gap vs the Elo margin, paired bootstrap (10,000 resamples): [-0.478, -0.194].

## Total

| Model | MAE | RMSE | Bias |
|---|---|---|---|
| League scoring level | 15.91 | 19.892 | -0.66 |
| Last season's mean | 16.02 | 20.185 | -3.57 |
| **Anchored** | 15.13 | 18.993 | +1.31 |
| Ridge | 15.18 | 19.030 | +2.04 |
| LightGBM | 15.12 | 18.978 | +1.44 |

RMSE gap vs the league scoring level: [-1.237, -0.558].

## Checks

- 80% range coverage (sigma from rolling validation): margin 78.5%, total 79.3%.
- Each team's points: MAE 9.47 (Elo margin + league level 9.80).
- The margin's implied win chance: log loss 0.5872 (Elo margin 0.6017; the win model, calibrated, 0.5866). Picks right: margin 68.7%, win model 68.1%.
- Favorite differs from the win model's in 3.5% of games; 10.8% are under 1 point (Even), outside those 0.4%.

# Projected score on the postseason (Phase 19)

The score champion's recipe fit on every regular-season game through each season, then that season's play-in and playoff games predicted: 779 games, 2016-17..2024-25. Elo margin RMSE 14.66, model 14.63; league level total RMSE 21.33, model 19.94 (bias +8.28: projected minus real).

## Mean total by postseason

| Season | Games | Real | Projected | League level |
|---|---|---|---|---|
| 2016-17 | 79 | 212.1 | 214.2 | 211.4 |
| 2017-18 | 82 | 208.9 | 215.9 | 213.9 |
| 2018-19 | 82 | 215.4 | 224.9 | 223.7 |
| 2019-20 | 84 | 219.5 | 224.2 | 227.5 |
| 2020-21 | 91 | 221.1 | 227.9 | 225.7 |
| 2021-22 | 93 | 212.9 | 222.2 | 228.6 |
| 2022-23 | 90 | 218.9 | 229.3 | 231.5 |
| 2023-24 | 88 | 211.5 | 225.9 | 222.9 |
| 2024-25 | 90 | 217.9 | 227.5 | 229.0 |

## The adjustments, walk-forward on 2018-19..2024-25

| Projection | Margin RMSE | Total RMSE | Total bias (projected - real) | Points MAE | Margin in 80% | Total in 80% |
|---|---|---|---|---|---|---|
| Champion as is | 14.56 | 20.65 | +9.25 | 10.08 | 78.3% | 75.2% |
| + total offset | 14.56 | 18.66 | +2.85 | 9.44 | 78.3% | 80.9% |
| + postseason ranges | 14.56 | 18.66 | +2.85 | 9.44 | 80.4% | 77.7% |
| **Chosen** | 14.56 | 18.66 | +2.85 | 9.44 | 80.4% | 80.9% |

Rules, fixed beforehand: the offset if it saves at least 0.1 points of total RMSE (**adopted**); postseason ranges per target if their coverage lands closer to 80% (**margin**).

Final adjustment, from all 2016-17..2024-25 postseasons: total offset -8.28, margin sigma 14.63, total sigma 18.74.

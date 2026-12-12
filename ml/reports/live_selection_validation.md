# Live win probability: model selection on 2024-25

Fit on 2019-20..2023-24 (5,991 games, every play, each game weighing the same); scored on each 2024-25 game's state at every minute of play (1,315 games, 63,470 states; the final buzzer isn't graded). The pregame chance is out of time for every game.

| Model | Log loss | Brier | Regular | Postseason |
|---|---:|---:|---:|---:|
| Pregame chance alone | 0.5952 | 0.2049 | 0.5912 | 0.6495 |
| Margin and time (no pregame input) | 0.5011 | 0.1708 | 0.4989 | 0.5316 |
| Logistic, time-scaled | 0.4562 | 0.1522 | 0.4518 | 0.5162 |
| **LightGBM (15 leaves)** | 0.4561 | 0.1520 | 0.4519 | 0.5141 |
| LightGBM (63 leaves) | 0.4563 | 0.1521 | 0.4521 | 0.5145 |

## By minute of the game (log loss)

| Minutes | States | Pregame chance alone | Margin and time (no pregame input) | Logistic, time-scaled | LightGBM (15 leaves) | LightGBM (63 leaves) |
|---|---:|---:|---:|---:|---:|---:|
| 0-6 | 7,890 | 0.5949 | 0.6765 | 0.5876 | 0.5893 | 0.5895 |
| 6-12 | 7,890 | 0.5949 | 0.6428 | 0.5697 | 0.5721 | 0.5721 |
| 12-18 | 7,890 | 0.5949 | 0.6035 | 0.5421 | 0.5424 | 0.5426 |
| 18-24 | 7,890 | 0.5949 | 0.5553 | 0.5046 | 0.5041 | 0.5043 |
| 24-30 | 7,890 | 0.5949 | 0.5029 | 0.4653 | 0.4659 | 0.4660 |
| 30-36 | 7,890 | 0.5949 | 0.4330 | 0.4059 | 0.4052 | 0.4053 |
| 36-42 | 7,890 | 0.5949 | 0.3527 | 0.3359 | 0.3344 | 0.3351 |
| 42-48 | 7,890 | 0.5949 | 0.2407 | 0.2346 | 0.2335 | 0.2337 |
| overtime | 350 | 0.6503 | 0.5412 | 0.5443 | 0.5062 | 0.5058 |

## Calibration: LightGBM (15 leaves)

| Predicted | Actual | States |
|---:|---:|---:|
| 0.030 | 0.023 | 6,841 |
| 0.149 | 0.148 | 5,010 |
| 0.250 | 0.286 | 5,498 |
| 0.352 | 0.367 | 5,240 |
| 0.451 | 0.443 | 5,283 |
| 0.551 | 0.566 | 5,993 |
| 0.652 | 0.647 | 5,555 |
| 0.752 | 0.737 | 6,191 |
| 0.851 | 0.844 | 6,998 |
| 0.967 | 0.963 | 10,861 |

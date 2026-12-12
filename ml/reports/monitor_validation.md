# Model monitoring: both checks on past seasons

History: 2017-18..2024-25, regular season and postseason. The win chance and projected score from the weekly walk-forward backfills (as published); the player projections fit once per season on every earlier season (on 2024-25 within 0.01 of the weekly walk-forward's points error). 2025-26 is a check only; nothing was set from it.

## Why two checks

The rule first planned (last 200 games, one-sided z > 1.645, 7 game days in a row) fired on the history: Win chance vs Elo: 2018-03-11 (29 game days), 2020-02-06 (9 game days). Those were real dips (the model trailing Elo for a month), and the rule was slow: single games are noisy, so a 200-game window takes weeks to notice even a model stuck at 50%. Pipeline breaks show up in the predictions themselves, the same day, so the prediction check handles those and the results check is kept strict enough to stay quiet (the user's decision, 2026-12-12).

## Prediction check

Over the last 3 game days of published predictions (at least 8): the correlation of the model with its baseline (win chances on the log-odds scale), the mean shift (model − baseline) and the model's spread. Bounds: 0.05 below the lowest correlation in the history, 10% of the shift's range beyond either end, 80% of the lowest spread. So by construction it never fires on the history.

| Model | Agreement at least | Shift within | Spread at least |
|---|---:|---:|---:|
| Win chance vs Elo | 0.47 | -0.39..+0.44 | 0.17 |
| Projected margin vs Elo margin | 0.40 | -2.28..+2.67 | 1.25 |
| Projected total vs league scoring level | – | -16.23..+10.01 | 1.77 |
| Player points vs last-10 average | 0.82 | -1.89..+2.60 | 3.48 |
| Player rebounds vs last-10 average | 0.85 | -0.32..+0.75 | 1.58 |
| Player assists vs last-10 average | 0.86 | -0.56..+0.62 | 1.33 |

## Results check

Every graded game: the model's error minus its baseline's (log loss for the win chance, squared error for the score, absolute error per player averaged per game). Rules tried (window, z, game days in a row), with alerts on the history and the slowest catch of a win chance flat at 50% / a margin of zero across the eight seasons:

| Window | z | Days | Alerts on the history | Flat win chance | Zero margin |
|---:|---:|---:|---|---:|---:|
| 50 | 1.645 | 3 | win 3, margin 1 | 28 | 28 |
| 50 | 1.645 | 5 | win 2 | 91 | 30 |
| 50 | 1.645 | 7 | win 2 | 93 | 93 |
| 50 | 2.326 | 3 | win 1 | 124 | 125 |
| 50 | 2.326 | 5 | none | 126 | 127 |
| 50 | 2.326 | 7 | none | never | never |
| 50 | 3.09 | 3 | none | never | never |
| 50 | 3.09 | 5 | none | never | never |
| 50 | 3.09 | 7 | none | never | never |
| 100 | 1.645 | 3 | win 5 | 28 | 33 |
| 100 | 1.645 | 5 | win 2 | 89 | 35 |
| 100 | 1.645 | 7 | win 1 | 91 | 37 |
| 100 | 2.326 | 3 | win 1 | 90 | 38 |
| 100 | 2.326 | 5 | win 1 | 92 | 91 |
| 100 | 2.326 | 7 | none | 94 | 128 |
| 100 | 3.09 | 3 | none | never | 126 |
| 100 | 3.09 | 5 | none | never | 128 |
| 100 | 3.09 | 7 | none | never | 130 |
| 200 | 1.645 | 3 | win 2 | 32 | 31 |
| 200 | 1.645 | 5 | win 2 | 34 | 33 |
| 200 | 1.645 | 7 | win 2 | 36 | 35 |
| 200 | 2.326 | 3 | win 1 | 89 | 46 |
| 200 | 2.326 | 5 | win 1 | 91 | 48 |
| 200 | 2.326 | 7 | win 1 | 93 | 50 |
| **200** | **3.09** | **3** | none | 90 | 89 |
| 200 | 3.09 | 5 | none | 131 | 127 |
| 200 | 3.09 | 7 | none | 133 | 129 |

Chosen: the quickest of the quiet rules, **last 200 games, z > 3.09, 3 game days in a row**.

## Catching breaks

Each break starts at the season's first January game; game days until each check fires, range across the 8 seasons.

| Model | Break | Prediction check | Results check |
|---|---|---:|---:|
| Win chance vs Elo | flat at 50% | 2–3 | 20–90 |
| Win chance vs Elo | on the wrong games | 1–3 | 15–54 |
| Projected margin vs Elo margin | zero | 2–3 | 17–89 |
| Projected margin vs Elo margin | on the wrong games | 1–3 | 18–45 |
| Projected total vs league scoring level | 15 points high | 2–3 | 14–33 |
| Projected total vs league scoring level | on the wrong games | never | 22–88, missed in 4 of 8 |
| Player points vs last-10 average | at 50% | 1–2 | 3–7 |
| Player points vs last-10 average | on the wrong players | 1 | 3–7 |
| Player rebounds vs last-10 average | at 50% | 1–2 | 3–8 |
| Player rebounds vs last-10 average | on the wrong players | 1 | 3–7 |
| Player assists vs last-10 average | at 50% | 1–2 | 3–10 |
| Player assists vs last-10 average | on the wrong players | 1 | 3–6 |

## 2025-26 (check)

- Win chance vs Elo: prediction check alerts none; results check alerts none.
- Projected margin vs Elo margin: prediction check alerts none; results check alerts none.
- Projected total vs league scoring level: prediction check alerts none; results check alerts none.
- Player points vs last-10 average: prediction check alerts none; results check alerts none.
- Player rebounds vs last-10 average: prediction check alerts none; results check alerts none.
- Player assists vs last-10 average: prediction check alerts none; results check alerts none.

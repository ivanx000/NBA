# Postseason validation (Phase 19)

Walk-forward over the 2016-17..2024-25 postseasons: for each, the champion recipe (**Anchored**) fit on every regular-season game through that season, its calibrator out of time on that regular season, then every play-in and playoff game predicted (779 games; home teams won 58.5%). The 2025-26 postseason is left for the one-time test.

| Model | Log loss ↓ | Brier ↓ | Accuracy ↑ | AUC ↑ | ECE ↓ |
|---|---|---|---|---|---|
| Home team | 0.6788 | 0.2428 | 58.5% | 0.4997 | 0.0097 |
| Elo | 0.6437 | 0.2263 | 64.4% | 0.6461 | 0.0361 |
| Anchored | 0.6412 | 0.2246 | 64.2% | 0.6600 | 0.0295 |

Better than Elo in 7 of 9 postseasons.

### playin

| Model | Log loss ↓ | Brier ↓ | Accuracy ↑ | AUC ↑ | ECE ↓ |
|---|---|---|---|---|---|
| Home team | 0.6519 | 0.2295 | 67.7% | 0.5810 | 0.1073 |
| Elo | 0.6198 | 0.2142 | 67.7% | 0.6810 | 0.0939 |
| Anchored | 0.6395 | 0.2231 | 74.2% | 0.6095 | 0.2093 |

### playoffs

| Model | Log loss ↓ | Brier ↓ | Accuracy ↑ | AUC ↑ | ECE ↓ |
|---|---|---|---|---|---|
| Home team | 0.6799 | 0.2434 | 58.2% | 0.5012 | 0.0056 |
| Elo | 0.6447 | 0.2268 | 64.3% | 0.6463 | 0.0341 |
| Anchored | 0.6413 | 0.2247 | 63.8% | 0.6618 | 0.0268 |

## By postseason (log loss)

| Season | Games | Home won | Elo | Anchored | + postseason Platt |
|---|---|---|---|---|---|
| 2016-17 | 79 | 57.0% | 0.5925 | 0.6165 | 0.6165 |
| 2017-18 | 82 | 70.7% | 0.6186 | 0.6336 | 0.6336 |
| 2018-19 | 82 | 56.1% | 0.6354 | 0.6349 | 0.6573 |
| 2019-20 | 84 | 48.8% | 0.6876 | 0.6625 | 0.6696 |
| 2020-21 | 91 | 58.2% | 0.6453 | 0.6381 | 0.6351 |
| 2021-22 | 93 | 60.2% | 0.6500 | 0.6495 | 0.6473 |
| 2022-23 | 90 | 58.9% | 0.6744 | 0.6590 | 0.6605 |
| 2023-24 | 88 | 60.2% | 0.6307 | 0.6249 | 0.6222 |
| 2024-25 | 90 | 56.7% | 0.6520 | 0.6483 | 0.6533 |

## Calibration (Anchored, favorite's side)

| Model said | Games | Said | Won |
|---|---|---|---|
| (0.499, 0.6] | 377 | 55.0% | 56.0% |
| (0.6, 0.7] | 268 | 64.4% | 70.5% |
| (0.7, 0.8] | 122 | 73.9% | 74.6% |
| (0.8, 1.0] | 12 | 83.0% | 75.0% |

## The one candidate adjustment

Postseason Platt (refit on the earlier postseasons' predictions), on 2018-19..2024-25: log loss 0.6491 against 0.6454 without it. Rule, fixed beforehand: adopt only if it saves at least 0.002. **Not adopted.**

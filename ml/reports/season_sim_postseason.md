# Season simulator: the postseason (Phase 19)

Seasons 2021-22, 2022-23, 2023-24, 2024-25, simulated on the first day of the play-in and of each playoff round (4,000 simulations). **follows** keeps the real play-in results and series scores played so far and simulates the rest, with ratings updated through the real postseason games; **frozen** is the odds from before the play-in, carried forward. Lower is better.

| Stage | Config | playoffs (Brier) | round2 (Brier) | conf_finals (Brier) | finals (Brier) | title (Brier) |
|---|---|---|---|---|---|---|
| play-in | follows | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |
| play-in | frozen | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |
| round 1 | follows | 0.0000 | 0.0838 | 0.0911 | 0.0488 | 0.0229 |
| round 1 | frozen | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |
| round 2 | follows | 0.0000 | 0.0141 | 0.0741 | 0.0467 | 0.0218 |
| round 2 | frozen | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |
| conference finals | follows | 0.0000 | 0.0000 | 0.0000 | 0.0326 | 0.0210 |
| conference finals | frozen | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |
| finals | follows | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0125 |
| finals | frozen | 0.0376 | 0.0842 | 0.0916 | 0.0489 | 0.0227 |

## The bracket matches the real one

For every series already over on a stage's first day, the largest gap between its winner's chance of the next round and 1, and its loser's and 0 (0 = every simulation has the real bracket).

| Next round | Largest gap |
|---|---|
| round2 | 0.0000 |
| conf_finals | 0.0000 |
| finals | 0.0000 |

"""The play-in tournament and the playoffs, vectorized across simulations.

Every array has one row per simulation. Game probabilities come from each simulation's own Elo
ratings (``ratings``, shape sims x teams) with the season's home edge; ratings don't move during
the postseason.

- **Play-in:** seed 7 hosts 8 (winner is the 7 seed); 9 hosts 10; the 7-8 loser hosts the 9-10
  winner for the 8 seed.
- **Playoffs:** a fixed bracket (1-8 and 4-5 meet in round 2, as do 3-6 and 2-7), best of seven
  in a 2-2-1-1-1 format with home court to the better seed. In the Finals home court goes to the
  team with more wins (a coin flip on a tie).

A best-of-seven is simulated as all seven games: whoever wins at least four of them is the team
that would have won four first, so the result is the same and the arrays stay rectangular.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOME_PATTERN = np.array([True, True, False, False, True, False, True])  # better seed at home


def win_prob(home: np.ndarray, away: np.ndarray, hfa: float) -> np.ndarray:
    return 1.0 / (1.0 + 10.0 ** (-(home + hfa - away) / 400.0))


def _rating(ratings: np.ndarray, team: np.ndarray) -> np.ndarray:
    return np.take_along_axis(ratings, team[:, None], axis=1)[:, 0]


def single_game(home, away, ratings, hfa, rng) -> tuple[np.ndarray, np.ndarray]:
    """(winner, loser) of one game per simulation."""
    p = win_prob(_rating(ratings, home), _rating(ratings, away), hfa)
    home_won = rng.random(len(home)) < p
    return np.where(home_won, home, away), np.where(home_won, away, home)


def series(better, worse, ratings, hfa, rng) -> np.ndarray:
    """Winner of a best-of-seven per simulation; ``better`` has home court."""
    rb, rw = _rating(ratings, better), _rating(ratings, worse)
    p_home = win_prob(rb, rw, hfa)  # better team at home
    p_away = 1.0 - win_prob(rw, rb, hfa)  # better team on the road
    p = np.where(HOME_PATTERN, p_home[:, None], p_away[:, None])
    better_won = (rng.random(p.shape) < p).sum(axis=1) >= 4
    return np.where(better_won, better, worse)


@dataclass
class Postseason:
    """Boolean arrays (sims x teams): who got how far."""

    playoffs: np.ndarray
    round2: np.ndarray
    conf_finals: np.ndarray
    finals: np.ndarray
    champion: np.ndarray


def _mark(n_teams: int, *teams: np.ndarray) -> np.ndarray:
    out = np.zeros((len(teams[0]), n_teams), dtype=bool)
    rows = np.arange(len(teams[0]))
    for t in teams:
        out[rows, t] = True
    return out


def conference(seeds: np.ndarray, ratings, hfa, rng) -> tuple[list[np.ndarray], ...]:
    """Play-in and three rounds for one conference. ``seeds``: sims x 15 team indices, best first.
    Returns (playoff teams, round-2 teams, conference finalists, champion)."""
    s7, l78 = single_game(seeds[:, 6], seeds[:, 7], ratings, hfa, rng)
    w910, _ = single_game(seeds[:, 8], seeds[:, 9], ratings, hfa, rng)
    s8, _ = single_game(l78, w910, ratings, hfa, rng)
    bracket = [seeds[:, i] for i in range(6)] + [s7, s8]  # index = seed - 1

    def seed_number(team: np.ndarray) -> np.ndarray:
        n = np.full(len(team), 99)
        for i, t in enumerate(bracket):
            n = np.where(team == t, i, n)
        return n

    def matchup(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        a_better = seed_number(a) <= seed_number(b)
        return series(np.where(a_better, a, b), np.where(a_better, b, a), ratings, hfa, rng)

    # Round 1 in bracket order: (1, 8), (4, 5), (3, 6), (2, 7); round 2 pairs neighbours.
    r1 = [matchup(bracket[a], bracket[b]) for a, b in ((0, 7), (3, 4), (2, 5), (1, 6))]
    r2 = [matchup(r1[0], r1[1]), matchup(r1[2], r1[3])]
    champ = matchup(r2[0], r2[1])
    return bracket, r1, r2, [champ]


def postseason(east: np.ndarray, west: np.ndarray, wins: np.ndarray, ratings: np.ndarray,
               hfa: float, key: np.ndarray, rng: np.random.Generator) -> Postseason:  # fmt: skip
    """Both conferences, then the Finals. ``wins`` and ``key`` (sims x teams) decide Finals
    home court."""
    n_teams = ratings.shape[1]
    e = conference(east, ratings, hfa, rng)
    w = conference(west, ratings, hfa, rng)
    ce, cw = e[3][0], w[3][0]
    rows = np.arange(len(ce))
    score_e = wins[rows, ce] + key[rows, ce] * 0.5  # key < 1, so it only breaks ties
    score_w = wins[rows, cw] + key[rows, cw] * 0.5
    east_home = score_e > score_w
    champ = series(np.where(east_home, ce, cw), np.where(east_home, cw, ce), ratings, hfa, rng)
    return Postseason(
        playoffs=_mark(n_teams, *e[0], *w[0]),
        round2=_mark(n_teams, *e[1], *w[1]),
        conf_finals=_mark(n_teams, *e[2], *w[2]),
        finals=_mark(n_teams, ce, cw),
        champion=_mark(n_teams, champ),
    )

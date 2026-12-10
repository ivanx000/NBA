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

**Real results** (``Known``, Phase 19): once the postseason starts, a play-in game that was played
keeps its real winner, and a series keeps its real games: only the rest are simulated. Matchups
are found by the pair of teams, which meet at most once in the play-in and once in the playoffs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HOME_PATTERN = np.array([True, True, False, False, True, False, True])  # better seed at home


@dataclass
class Known:
    """Real postseason results so far, by team index: ``games`` maps a play-in pair (low, high)
    to its winner; ``series`` maps a playoff pair (low, high) to (low's wins, high's wins)."""

    games: dict[tuple[int, int], int] = field(default_factory=dict)
    series: dict[tuple[int, int], tuple[int, int]] = field(default_factory=dict)

    @classmethod
    def from_games(cls, played: pd.DataFrame, idx: dict[int, int]) -> Known:
        """From a season's played play-in and playoff games (staged format)."""
        known = cls()
        for r in played.itertuples(index=False):
            h, a = idx.get(r.home_team_id), idx.get(r.away_team_id)
            if h is None or a is None:
                continue
            winner = h if r.home_pts > r.away_pts else a
            pair = (min(h, a), max(h, a))
            if r.season_type == "playin":
                known.games[pair] = winner
            elif r.season_type == "playoffs":
                lo, hi = known.series.get(pair, (0, 0))
                known.series[pair] = (lo + (winner == pair[0]), hi + (winner == pair[1]))
        return known


NONE = Known()

# The higher seed is at home in games 1, 2, 5 and 7 of a series.
HIGHER_AT_HOME = {"1", "2", "5", "7"}


def real_seeds(games: pd.DataFrame, idx: dict[int, int]) -> dict[int, int]:
    """Regular-season seeds the real postseason has fixed, as team index -> seed (1..10), from
    play-in and round-1 games (played or scheduled with both teams). Game ids carry the bracket:
    round-1 series ``k`` (0-3 East, 4-7 West) is seed ``k % 4 + 1`` against ``8 - k % 4``, and
    the first play-in round's series 0 and 2 are 7 against 8, 1 and 3 are 9 against 10, the
    higher seed at home. Round 1's 7 and 8 seeds come out of the play-in, so only its seeds 1-6
    are taken; the play-in gives 7-10."""
    seeds: dict[int, int] = {}
    for r in games.dropna(subset=["home_team_id", "away_team_id"]).itertuples(index=False):
        gid = str(r.game_id)
        h, a = idx.get(int(r.home_team_id)), idx.get(int(r.away_team_id))
        if h is None or a is None or gid[7] != "1":
            continue
        k = int(gid[8])
        if gid[:3] == "004":
            high, low = (k % 4 + 1, 8 - k % 4)
            home_high = gid[9] in HIGHER_AT_HOME
        elif gid[:3] == "005" and k < 4:
            high, low = (7, 8) if k % 2 == 0 else (9, 10)
            home_high = True
        else:
            continue
        for team, seed in zip((h, a), (high, low) if home_high else (low, high), strict=True):
            if gid[:3] == "005" or seed <= 6:
                seeds[team] = seed
    return seeds


def fix_seeds(order: np.ndarray, fixed: dict[int, int]) -> np.ndarray:
    """``order`` (sims x 15, best first) with each fixed team moved to its real seed (the team
    there takes its place)."""
    out = order.copy()
    rows = np.arange(len(out))
    for team, seed in fixed.items():
        here = out == team
        if not here.any(axis=1).all():
            continue  # not in this conference
        cur = here.argmax(axis=1)
        occupant = out[:, seed - 1].copy()
        out[rows, cur] = occupant
        out[:, seed - 1] = team
    return out


def _pair_mask(x: np.ndarray, y: np.ndarray, pair: tuple[int, int]) -> np.ndarray:
    return (np.minimum(x, y) == pair[0]) & (np.maximum(x, y) == pair[1])


def win_prob(home: np.ndarray, away: np.ndarray, hfa: float) -> np.ndarray:
    return 1.0 / (1.0 + 10.0 ** (-(home + hfa - away) / 400.0))


def _rating(ratings: np.ndarray, team: np.ndarray) -> np.ndarray:
    return np.take_along_axis(ratings, team[:, None], axis=1)[:, 0]


def single_game(home, away, ratings, hfa, rng, known: Known = NONE):
    """(winner, loser) of one game per simulation; a game already played keeps its winner."""
    p = win_prob(_rating(ratings, home), _rating(ratings, away), hfa)
    home_won = rng.random(len(home)) < p
    for pair, winner in known.games.items():
        hit = _pair_mask(home, away, pair)
        home_won[hit] = home[hit] == winner
    return np.where(home_won, home, away), np.where(home_won, away, home)


def series(better, worse, ratings, hfa, rng, known: Known = NONE) -> np.ndarray:
    """Winner of a best-of-seven per simulation; ``better`` has home court. A series under way
    keeps its real games: the first ones count as played and only the rest are drawn."""
    rb, rw = _rating(ratings, better), _rating(ratings, worse)
    p_home = win_prob(rb, rw, hfa)  # better team at home
    p_away = 1.0 - win_prob(rw, rb, hfa)  # better team on the road
    p = np.where(HOME_PATTERN, p_home[:, None], p_away[:, None])
    draws = rng.random(p.shape) < p
    cols = np.arange(7)
    for pair, (w_lo, w_hi) in known.series.items():
        hit = _pair_mask(better, worse, pair)
        if not hit.any():
            continue
        wb = np.where(better[hit] == pair[0], w_lo, w_hi)[:, None]  # the better seed's wins
        played = w_lo + w_hi
        draws[hit] = np.where(cols < played, cols < wb, draws[hit])
    better_won = draws.sum(axis=1) >= 4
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


def conference(seeds: np.ndarray, ratings, hfa, rng,
               known: Known = NONE) -> tuple[list[np.ndarray], ...]:  # fmt: skip
    """Play-in and three rounds for one conference. ``seeds``: sims x 15 team indices, best first.
    Returns (playoff teams, round-2 teams, conference finalists, champion)."""
    s7, l78 = single_game(seeds[:, 6], seeds[:, 7], ratings, hfa, rng, known)
    w910, _ = single_game(seeds[:, 8], seeds[:, 9], ratings, hfa, rng, known)
    s8, _ = single_game(l78, w910, ratings, hfa, rng, known)
    bracket = [seeds[:, i] for i in range(6)] + [s7, s8]  # index = seed - 1

    def seed_number(team: np.ndarray) -> np.ndarray:
        n = np.full(len(team), 99)
        for i, t in enumerate(bracket):
            n = np.where(team == t, i, n)
        return n

    def matchup(a: np.ndarray, b: np.ndarray) -> np.ndarray:
        a_better = seed_number(a) <= seed_number(b)
        return series(np.where(a_better, a, b), np.where(a_better, b, a), ratings, hfa, rng,
                      known)  # fmt: skip

    # Round 1 in bracket order: (1, 8), (4, 5), (3, 6), (2, 7); round 2 pairs neighbours.
    r1 = [matchup(bracket[a], bracket[b]) for a, b in ((0, 7), (3, 4), (2, 5), (1, 6))]
    r2 = [matchup(r1[0], r1[1]), matchup(r1[2], r1[3])]
    champ = matchup(r2[0], r2[1])
    return bracket, r1, r2, [champ]


def postseason(east: np.ndarray, west: np.ndarray, wins: np.ndarray, ratings: np.ndarray,
               hfa: float, key: np.ndarray, rng: np.random.Generator,
               known: Known = NONE) -> Postseason:  # fmt: skip
    """Both conferences, then the Finals. ``wins`` and ``key`` (sims x teams) decide Finals
    home court. ``known``: real results so far."""
    n_teams = ratings.shape[1]
    e = conference(east, ratings, hfa, rng, known)
    w = conference(west, ratings, hfa, rng, known)
    ce, cw = e[3][0], w[3][0]
    rows = np.arange(len(ce))
    score_e = wins[rows, ce] + key[rows, ce] * 0.5  # key < 1, so it only breaks ties
    score_w = wins[rows, cw] + key[rows, cw] * 0.5
    east_home = score_e > score_w
    champ = series(np.where(east_home, ce, cw), np.where(east_home, cw, ce), ratings, hfa, rng,
                   known)  # fmt: skip
    return Postseason(
        playoffs=_mark(n_teams, *e[0], *w[0]),
        round2=_mark(n_teams, *e[1], *w[1]),
        conf_finals=_mark(n_teams, *e[2], *w[2]),
        finals=_mark(n_teams, ce, cw),
        champion=_mark(n_teams, champ),
    )

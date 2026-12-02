"""Standings order with the NBA's tiebreakers, simplified.

Teams are ordered by wins. Ties are broken the NBA way where the simulation knows enough:

- **Two teams:** head-to-head win %, then division winner, then conference wins, then a coin flip.
- **Three or more:** division winner, then head-to-head win % among the tied teams, then
  conference wins, then a coin flip.

When a step splits a group, each smaller group starts again from the top with the rule for its
size (as the NBA does). Steps the simulation can't follow (record against playoff teams, point
differential) are left out. Every team plays the same number of conference games, so conference
wins stand in for conference win %. The coin flip is a random key drawn once per simulation, so a
tie is always broken the same way within one simulated season.

All functions work on one simulated season, with plain Python lists for speed (they run once per
division and conference for every simulation).
"""

from __future__ import annotations

from collections.abc import Sequence

Matrix = Sequence[Sequence[int]]


def _h2h_pct(team: int, group: Sequence[int], h2h: Matrix) -> float:
    won = sum(h2h[team][o] for o in group if o != team)
    played = won + sum(h2h[o][team] for o in group if o != team)
    return round(won / played, 9) if played else 0.5


def break_tie(
    group: list[int],
    h2h: Matrix,
    conf_wins: Sequence[int],
    div_winner: Sequence[bool],
    key: Sequence[float],
) -> list[int]:
    """Order a group of teams tied on wins, best first."""
    if len(group) == 1:
        return group
    criteria = (
        [lambda t: _h2h_pct(t, group, h2h), lambda t: div_winner[t]]
        if len(group) == 2
        else [lambda t: div_winner[t], lambda t: _h2h_pct(t, group, h2h)]
    )
    criteria += [lambda t: conf_wins[t], lambda t: key[t]]
    for crit in criteria:
        values = {t: crit(t) for t in group}
        if len(set(values.values())) > 1:
            out: list[int] = []
            for v in sorted(set(values.values()), reverse=True):
                out += break_tie([t for t in group if values[t] == v], h2h, conf_wins,
                                 div_winner, key)  # fmt: skip
            return out
    return group  # unreachable while keys are distinct


def rank(
    teams: Sequence[int],
    wins: Sequence[int],
    h2h: Matrix,
    conf_wins: Sequence[int],
    div_winner: Sequence[bool],
    key: Sequence[float],
) -> list[int]:
    """``teams`` ordered best first: by wins, ties broken by ``break_tie``."""
    out: list[int] = []
    by_wins: dict[int, list[int]] = {}
    for t in teams:
        by_wins.setdefault(wins[t], []).append(t)
    for w in sorted(by_wins, reverse=True):
        out += break_tie(by_wins[w], h2h, conf_wins, div_winner, key)
    return out

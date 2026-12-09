"""Freshness check: every scheduled game on a date (regular season, play-in, playoffs) needs a live
prediction. A playoff "if necessary" game whose series is already over is never played, so it
doesn't count."""

from __future__ import annotations

from datetime import date

from sqlalchemy import Engine, text

MISSING_SQL = text("""
    with series_wins as (
      -- per playoff series (team a = the lower id): the most wins either team has so far
      select season, least(home_team_id, away_team_id) as a,
             greatest(home_team_id, away_team_id) as b,
             greatest(
               count(*) filter (where (home_score > away_score) = (home_team_id < away_team_id)),
               count(*) filter (where (home_score > away_score) <> (home_team_id < away_team_id))
             ) as most
      from games
      where season_type = 'playoffs' and status = 'final'
      group by 1, 2, 3
    )
    select g.game_id
    from games g
    left join game_predictions p
      on p.game_id = g.game_id and p.is_pregame and p.source = 'live'
    left join series_wins s
      on s.season = g.season and s.a = least(g.home_team_id, g.away_team_id)
         and s.b = greatest(g.home_team_id, g.away_team_id)
    where g.game_date = :day
      and g.season_type in ('regular', 'playin', 'playoffs')
      and g.status <> 'postponed'
      and not (g.season_type = 'playoffs' and coalesce(s.most, 0) >= 4)
      and (not :upcoming_only or g.tipoff_utc > now())
    group by g.game_id
    having count(p.game_id) = 0
    order by g.game_id
""")


def missing_predictions(engine: Engine, day: date, upcoming_only: bool = False) -> list[str]:
    """Games on ``day`` without a live pregame prediction. ``upcoming_only`` ignores games that
    have already tipped off (nothing can be published for them any more)."""
    params = {"day": day, "upcoming_only": upcoming_only}
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(MISSING_SQL, params)]

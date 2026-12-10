"""Season odds in Postgres (publish/odds.py), against the real migrations.

Uses the same local test database as tests/test_db.py (`docker compose up -d db`); skipped
without one.
"""

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import text

from test_db import BOS, NYK, engine  # noqa: F401  (the fixture)
from tipoff.publish.odds import add_schedule_finals, publish_odds, published_probs

DAY = date(2026, 11, 28)


def _odds(title: float, rows=((BOS, 0.6), (NYK, 0.4))) -> pd.DataFrame:
    out = pd.DataFrame([
        {"team_id": t, "conference": "East", "wins_now": 10, "losses_now": 5, "wins_mean": 50.0,
         "losses_mean": 32.0, "wins_p10": 44.0, "wins_p90": 56.0, "seed_probs": [p] + [0.0] * 14,
         "top6_prob": p, "playin_prob": 0.1, "playoff_prob": 0.9, "round2_prob": 0.5,
         "conf_finals_prob": 0.3, "finals_prob": 0.2, "title_prob": title * p, "rating": 1600.0}
        for t, p in rows
    ])  # fmt: skip
    out.attrs.update(season="2026-27", as_of=DAY, n_sims=100, method="elo-hot-v1")
    return out


def test_publish_replaces_the_days_rows(engine):  # noqa: F811
    assert publish_odds(engine, _odds(0.1)) == 2
    publish_odds(engine, _odds(0.5))
    with engine.connect() as conn:
        rows = conn.execute(
            text("select team_id, title_prob, seed_probs from season_odds order by team_id")
        ).all()
    assert len(rows) == 2
    assert {r.team_id: round(r.title_prob, 3) for r in rows} == {BOS: 0.3, NYK: 0.2}
    assert len(rows[0].seed_probs) == 15


def test_published_probs_reads_todays_predictions(engine):  # noqa: F811
    with engine.begin() as conn:
        conn.execute(text(
            "insert into games (game_id, season, game_date, home_team_id, away_team_id, status) "
            "values ('0022600301', '2026-27', :d, :h, :a, 'scheduled'),"
            "       ('0022600302', '2026-27', :d2, :h, :a, 'scheduled')"),
            {"d": DAY, "d2": date(2026, 11, 29), "h": BOS, "a": NYK})  # fmt: skip
        conn.execute(text(
            "insert into model_versions (model_version, kind, trained_at) "
            "values ('game-v4', 'game', now())"))  # fmt: skip
        conn.execute(text(
            "insert into game_predictions (game_id, model_version, generated_at, home_win_prob, "
            "factors, features_hash) values "
            "('0022600301', 'game-v4', now(), 0.7, '[]', 'h'),"
            "('0022600302', 'game-v4', now(), 0.4, '[]', 'h')"))  # fmt: skip
    assert published_probs(engine, DAY) == {"0022600301": pytest.approx(0.7)}


def test_schedule_finals_fill_in_unstaged_games():
    history = pd.DataFrame({"game_id": ["0022600001"], "season": "2026-27"})
    schedule = pd.DataFrame({
        "game_id": ["0022600001", "0022600002", "0022600003"],
        "status": ["final", "final", "scheduled"], "game_date": ["2026-11-01"] * 3,
        "home_team_id": [BOS] * 3, "away_team_id": [NYK] * 3,
        "home_score": [100, 99, None], "away_score": [90, 101, None], "is_neutral": False,
    })  # fmt: skip
    out = add_schedule_finals(history, schedule, "2026-27")
    assert list(out["game_id"]) == ["0022600001", "0022600002"]
    assert not out.iloc[1]["home_win"]


def test_schedule_finals_keep_their_season_type():
    history = pd.DataFrame({"game_id": ["0022600001"], "season": "2026-27"})
    schedule = pd.DataFrame({
        "game_id": ["0052600101", "0042600101"], "status": ["final", "final"],
        "game_date": ["2027-04-14", "2027-04-18"], "home_team_id": [BOS, BOS],
        "away_team_id": [NYK, NYK], "home_score": [100, 99], "away_score": [90, 101],
        "is_neutral": False,
    })  # fmt: skip
    out = add_schedule_finals(history, schedule, "2026-27")
    assert list(out["season_type"].iloc[1:]) == ["playin", "playoffs"]

"""Phase 21: the monitor reads what's published, with results only for finished games."""

from datetime import timedelta

import pandas as pd

from test_db import NOW, _pred, engine  # noqa: F401  (the fixture)
from test_db_scores import _score
from tipoff.publish.monitor import read_frames
from tipoff.publish.publish import publish
from tipoff.publish.scores import publish_scores


def test_read_frames_grades_only_finished_games(engine):  # noqa: F811
    past, future = NOW - timedelta(days=2), NOW + timedelta(hours=6)
    publish(
        engine,
        pd.DataFrame(
            [
                _pred(
                    "0022600001",
                    past,
                    prob=0.7,
                    source="backfill",
                    status="final",
                    home_score=110,
                    away_score=100,
                    data_cutoff=pd.Timestamp(past.date()) - pd.Timedelta(days=1),
                )
            ]
        ),
    )
    publish(engine, pd.DataFrame([_pred("0022600002", future, prob=0.4)]))
    publish_scores(engine, pd.DataFrame([_score("0022600001", past, source="backfill",
                                                data_cutoff=past.date() - timedelta(days=1))]),
                   now=past - timedelta(hours=1))  # fmt: skip
    frames = read_frames(engine, ("2026-27",), players=False)
    win = frames["win"].set_index("game_id")
    assert win.loc["0022600001", "home_win"] == 1
    assert pd.isna(win.loc["0022600002", "home_win"])
    assert win.loc["0022600002", "home_win_prob"] == 0.4  # today's pick counts for the check
    score = frames["margin"].set_index("game_id")
    assert score.loc["0022600001", "margin_actual"] == 10
    assert score.loc["0022600001", "total_actual"] == 210
    assert frames["total"] is frames["margin"]
    assert "pts" not in frames

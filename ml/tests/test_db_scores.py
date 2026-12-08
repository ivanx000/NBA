"""Projected scores in Postgres (publish/scores.py), against the real migrations.

Uses the same local test database as tests/test_db.py (`docker compose up -d db`); skipped
without one.
"""

from datetime import timedelta

import pandas as pd
from sqlalchemy import text

from test_db import BOS, NOW, NYK, _pred, engine  # noqa: F401  (the fixture)
from tipoff.publish.publish import publish
from tipoff.publish.scores import publish_scores


def _score(game_id, tipoff, margin=4.0, source="live", version="score-v1", **extra):
    total = 226.0
    row = {
        "game_id": game_id, "season": "2026-27", "game_date": tipoff.date(), "tipoff_utc": tipoff,
        "home_team_id": BOS, "away_team_id": NYK, "is_neutral": False, "margin": margin,
        "total": total, "home_pts": (total + margin) / 2, "away_pts": (total - margin) / 2,
        "margin_lo": margin - 17, "margin_hi": margin + 17, "total_lo": total - 24,
        "total_hi": total + 24, "elo_margin": 3.0, "level_total": 225.0, "features_hash": "abc",
        "model_version": version, "mlflow_run_id": None, "trained_at": NOW,
        "train_window": "test", "generated_at": NOW, "source": source,
    }  # fmt: skip
    row.update(extra)
    return row


def _current(engine, game_id):  # noqa: F811
    with engine.connect() as conn:
        return conn.execute(
            text("select margin, source, model_version from current_score_predictions "
                 "where game_id = :g"), {"g": game_id}).first()  # fmt: skip


def test_live_scores_only_before_tipoff(engine):  # noqa: F811
    later, earlier = NOW + timedelta(hours=3), NOW - timedelta(hours=1)
    publish(engine, pd.DataFrame([_pred("0022600001", later), _pred("0022600002", earlier)]))
    res = publish_scores(engine, pd.DataFrame([_score("0022600001", later),
                                               _score("0022600002", earlier)]))  # fmt: skip
    assert res.written == 1 and res.skipped_started == ["0022600002"]
    assert _current(engine, "0022600001").margin == 4.0
    # Re-predicting before tip-off replaces the row.
    publish_scores(engine, pd.DataFrame([_score("0022600001", later, margin=-2.0)]))
    assert _current(engine, "0022600001").margin == -2.0
    with engine.connect() as conn:
        kind = conn.execute(text("select kind from model_versions "
                                 "where model_version = 'score-v1'")).scalar()  # fmt: skip
    assert kind == "score"


def test_a_started_games_score_is_never_replaced(engine):  # noqa: F811
    later = NOW + timedelta(hours=3)
    publish(engine, pd.DataFrame([_pred("0022600003", later)]))
    publish_scores(engine, pd.DataFrame([_score("0022600003", later)]))
    with engine.begin() as conn:  # the game tips off
        conn.execute(text("update games set tipoff_utc = now() - interval '5 minutes' "
                          "where game_id = '0022600003'"))  # fmt: skip
    # Even with a wrong clock in Python, the database refuses.
    publish_scores(engine, pd.DataFrame([_score("0022600003", later, margin=-9.0)]),
                         now=NOW - timedelta(days=1))  # fmt: skip
    assert _current(engine, "0022600003").margin == 4.0


def test_live_beats_backfill_and_backfill_never_replaces_live(engine):  # noqa: F811
    later = NOW + timedelta(hours=3)
    publish(engine, pd.DataFrame([_pred("0022600004", later)]))
    publish_scores(engine, pd.DataFrame([_score("0022600004", later)]))
    cutoff = pd.Timestamp(later.date()) - pd.Timedelta(days=1)
    publish_scores(engine, pd.DataFrame([_score("0022600004", later, margin=8.0,
                                                source="backfill", version="score-v1-wf",
                                                data_cutoff=cutoff)]))  # fmt: skip
    cur = _current(engine, "0022600004")
    assert (cur.margin, cur.source) == (4.0, "live")

"""The projected-score models (models/score.py)."""

import numpy as np
import pandas as pd
import pytest

from tipoff.features.build import league_level
from tipoff.features.columns import ANCHOR_FEATURES, TOTAL_FEATURES
from tipoff.models.score import Z80, ScoreModel, ScorePair, add_last_season_total


def _frame(n=4000, seed=7):
    rng = np.random.default_rng(seed)
    cols = sorted({*ANCHOR_FEATURES, *TOTAL_FEATURES})
    X = pd.DataFrame(rng.normal(size=(n, len(cols))), columns=cols)
    X["elo_diff"] = rng.normal(0, 100, n)
    X["league_total_pts"] = rng.normal(225, 5, n)
    return X, rng


def test_anchored_margin_recovers_the_anchor_and_adjustments():
    X, rng = _frame()
    f = ANCHOR_FEATURES[0]
    y = 0.044 * X["elo_diff"] + 2.0 + 3.0 * X[f] + rng.normal(0, 1, len(X))
    m = ScoreModel("margin", "anchored", lam=1e-6).fit(X, y)
    assert m.a == pytest.approx(0.044, abs=2e-3)
    assert m.b == pytest.approx(2.0, abs=0.1)
    j = m.features.index(f)
    assert m.coef[j] / m.scaler.scale_[j] == pytest.approx(3.0, abs=0.1)


def test_the_penalty_only_shrinks_the_adjustments():
    X, rng = _frame()
    y = 0.05 * X["elo_diff"] + 3.0 * X[ANCHOR_FEATURES[0]] + rng.normal(0, 1, len(X))
    m = ScoreModel("margin", "anchored", lam=1e9).fit(X, y)
    assert np.abs(m.coef).max() < 1e-3  # adjustments gone...
    assert m.a == pytest.approx(0.05, abs=3e-3)  # ...the anchor is not


def test_baselines():
    X, rng = _frame(200)
    y = rng.normal(2, 10, len(X))
    assert (ScoreModel("margin", "even").fit(X, y).predict(X) == 0).all()
    assert ScoreModel("margin", "home").fit(X, y).predict(X)[0] == pytest.approx(y.mean())
    level = ScoreModel("total", "level").fit(X, y).predict(X)
    assert np.array_equal(level, X["league_total_pts"].to_numpy())


def test_score_pair_adds_up():
    X, rng = _frame(500)
    margin, total = ScoreModel("margin", "elo", sigma=13.6), ScoreModel("total", "elo", sigma=18.7)
    pair = ScorePair(margin, total)
    pair.fit(X, 0.04 * X["elo_diff"] + rng.normal(0, 13, len(X)),
             X["league_total_pts"] + rng.normal(0, 18, len(X)))  # fmt: skip
    out = pair.predict(X)
    np.testing.assert_allclose(out["home_pts"] + out["away_pts"], out["total"])
    np.testing.assert_allclose(out["home_pts"] - out["away_pts"], out["margin"])
    np.testing.assert_allclose(out["margin_hi"] - out["margin"], Z80 * 13.6)
    assert ((out["margin_win_prob"] > 0.5) == (out["margin"] > 0)).all()


def test_league_level_uses_only_earlier_dates():
    d = pd.to_datetime(["2020-01-01", "2020-01-01", "2020-01-02", "2020-01-03"])
    games = pd.DataFrame({"game_id": list("abcd"), "game_date": d, "played": True,
                          "season_type": "regular", "home_pts": [100, 110, 120, 130],
                          "away_pts": [100, 100, 100, 100]})  # fmt: skip
    tl = pd.DataFrame({"game_id": list("aabbccdd"), "played": True,
                       "pace": [90, 90, 100, 100, 110, 110, 120, 120]})  # fmt: skip
    lvl = league_level(games, tl, n=2)
    assert np.isnan(lvl.loc["2020-01-01", "league_total_pts"])  # nothing before the first day
    assert lvl.loc["2020-01-02", "league_total_pts"] == 205  # a and b, not c
    assert lvl.loc["2020-01-03", "league_total_pts"] == 215  # the last 2: b and c
    assert lvl.loc["2020-01-03", "league_pace"] == 105


def test_last_season_total():
    df = pd.DataFrame({"season": ["2019-20", "2019-20", "2020-21"], "played": True,
                       "total_pts": [200.0, 210.0, 230.0]})  # fmt: skip
    out = add_last_season_total(df)
    assert np.isnan(out["last_season_total"].iloc[0])
    assert out["last_season_total"].iloc[2] == 205

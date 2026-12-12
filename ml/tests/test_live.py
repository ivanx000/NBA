"""Phase 20: play-by-play staging and the live win-probability model."""

from __future__ import annotations

import gzip
import json

import numpy as np
import pandas as pd
import pytest

from tipoff.ingest import pbp
from tipoff.ingest.http import PermanentHTTPError
from tipoff.models import live

HOME, AWAY = 1610612738, 1610612747


def _action(n, period, clock, home, away, team=0, kind="2pt"):
    return {"orderNumber": n * 10, "actionNumber": n, "period": period, "clock": clock,
            "scoreHome": str(home), "scoreAway": str(away), "possession": team,
            "actionType": kind}  # fmt: skip


def _doc(game_id="0022400001", overtime=False):
    acts = [
        _action(1, 1, "PT12M00.00S", 0, 0, 0, "period"),
        _action(2, 1, "PT11M40.00S", 2, 0, HOME),
        _action(3, 1, "PT11M40.00S", 2, 0, HOME, "substitution"),  # nothing changed
        _action(4, 1, "PT11M20.00S", 0, 0, AWAY, "freethrow"),  # a lagging score
        _action(5, 4, "PT00M00.00S", 100, 100 if overtime else 98, 0, "period"),
    ]
    if overtime:
        acts.append(_action(6, 5, "PT00M00.00S", 104, 101, 0, "game"))
    return {"game": {"gameId": game_id, "actions": acts}}


def test_clock_and_time_left():
    assert pbp.clock_seconds("PT11M43.00S") == 703.0
    assert pbp.clock_seconds("PT00M02.60S") == pytest.approx(2.6)
    assert pbp.time_left(1, 720.0) == 2880.0
    assert pbp.time_left(4, 30.0) == 30.0
    assert pbp.time_left(5, 120.0) == 120.0  # overtime: what's left of it
    assert pbp.elapsed(5, 0.0) == 2880.0 + 300.0
    assert pbp.elapsed(6, 300.0) == 2880.0 + 300.0


def test_parse_pbp_keeps_state_changes_from_the_home_side():
    df = pbp.parse_pbp(_doc(), HOME, AWAY)
    assert list(df["order"]) == [10, 20, 40, 50]  # the substitution changed nothing
    assert list(df["possession"]) == [0, 1, -1, 0]
    assert list(df["home_score"]) == [0, 2, 2, 100]  # the lagging 0 is carried forward
    assert df["seconds_left"].iloc[0] == 2880.0 and df["seconds_left"].iloc[-1] == 0.0


def test_stage_pbp_caches_skips_and_checks_the_final_score(tmp_path):
    games = pd.DataFrame({
        "game_id": ["0022400001", "0022400002", "0022400003"], "season": "2024-25",
        "game_date": pd.Timestamp("2024-10-22"), "home_team_id": HOME, "away_team_id": AWAY,
        "home_pts": [100, 104, 1], "away_pts": [98, 101, 0],
    })  # fmt: skip
    calls = []

    def fetch(url):
        calls.append(url)
        gid = url.rsplit("_", 1)[1][:10]
        if gid == "0022400003":
            raise PermanentHTTPError("403")
        return _doc(gid, overtime=gid == "0022400002")

    cache = pbp.PbpCache(tmp_path / "raw")
    res = pbp.stage_pbp(games, cache, tmp_path / "st", fetch)
    assert res == {"staged": 2, "missing": 1, "mismatch": 0, "failed": 0, "already": 0}
    raw = cache.path("2024-25", "0022400001")
    assert json.loads(gzip.decompress(raw.read_bytes()))["game"]["gameId"] == "0022400001"
    again = pbp.stage_pbp(games, pbp.PbpCache(tmp_path / "raw"), tmp_path / "st", fetch)
    assert again["already"] == 2 and again["missing"] == 1
    assert len(calls) == 3  # neither the cached games nor the 403 were asked for again
    staged = pbp.load_pbp(root=tmp_path / "st")
    assert set(staged["game_id"]) == {"0022400001", "0022400002"}

    bad = games.assign(home_pts=[99, 104, 1])  # a box score that disagrees
    res = pbp.stage_pbp(bad.iloc[:1].assign(game_id="0022400009"), cache, tmp_path / "st2",
                        lambda url: _doc("0022400009"))  # fmt: skip
    assert res["mismatch"] == 1


def test_model_inputs_use_only_the_row_itself():
    """No leakage: a state's inputs are computed from that row alone, so later plays (and the
    result) can't change them."""
    rows = pbp.parse_pbp(_doc(), HOME, AWAY).assign(prior=0.6)
    before = live.model_inputs(rows.iloc[:2])
    rows.loc[3, ["home_score", "away_score"]] = [0, 50]
    after = live.model_inputs(rows).iloc[:2]
    pd.testing.assert_frame_equal(before, after)


def _league(n_games=400, seed=0):
    """Synthetic games: a home edge drawn per game sets the prior and drives the scoring."""
    rng = np.random.default_rng(seed)
    rows, games, priors = [], [], []
    for i in range(n_games):
        gid = f"00224{i:05d}"
        edge = rng.normal(0, 0.03)
        prior = 1 / (1 + np.exp(-edge * 40))
        h = a = 0
        for k, t in enumerate(np.linspace(2880, 0, 97)):
            if k:  # the first row is the period's start, 0-0
                h += rng.binomial(2, 0.5 + edge)
                a += rng.binomial(2, 0.5 - edge)
            period = min(4, int((2880 - t) // 720) + 1)
            rows.append({"game_id": gid, "order": k, "period": period, "clock": t % 720,
                         "seconds_left": t, "elapsed": 2880 - t, "home_score": h,
                         "away_score": a, "possession": rng.choice([-1, 1]),
                         "action_type": "2pt"})  # fmt: skip
        if h == a:
            rows[-1]["home_score"] = h = h + 1
        games.append({"game_id": gid, "home_win": h > a, "season_type": "regular"})
        priors.append({"game_id": gid, "season": "2024-25", "prior": prior})
    return pd.DataFrame(rows), pd.DataFrame(priors), pd.DataFrame(games)


def test_live_models_learn_the_margin_and_beat_the_prior():
    pbp_rows, priors, games = _league()
    rows = live.training_rows(pbp_rows, priors, games)
    assert rows.groupby("game_id")["weight"].sum().round(9).eq(1).all()
    grid = live.minute_grid(rows)
    assert grid.groupby("game_id")["minute"].min().eq(0).all()
    assert (grid["seconds_left"] > 0).all()
    tipoff = grid[grid["minute"] == 0]
    assert (tipoff[["home_score", "away_score"]] == 0).all().all()

    train, valid = rows[rows["game_id"] < "0022400300"], grid[grid["game_id"] >= "0022400300"]
    y = valid["home_win"].to_numpy()
    scores = {k: live.log_loss(y, live.LiveModel(k).fit(train).predict(valid))
              for k in ("prior", "no_prior", "logistic")}  # fmt: skip
    assert scores["logistic"] < scores["prior"]
    assert scores["logistic"] < scores["no_prior"]
    model = live.LiveModel("logistic").fit(train)
    late = valid[valid["minute"] >= 46]
    p = model.predict(late)
    lead = (late["home_score"] - late["away_score"]).to_numpy()
    assert p[lead >= 10].min() > 0.9 and p[lead <= -10].max() < 0.1
    # At tip-off the chance follows the prior.
    p0 = model.predict(valid[valid["minute"] == 0])
    q = valid.loc[valid["minute"] == 0, "prior"].to_numpy()
    assert np.corrcoef(p0, q)[0, 1] > 0.99
    table = live.by_minute(valid, {"logistic": model.predict(valid)})
    assert table["minutes"].iloc[0] == "0-6"

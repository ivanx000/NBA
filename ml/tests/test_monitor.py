"""Phase 21: the model monitor's two checks on synthetic histories."""

import json
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest

from tipoff.publish.monitor import (
    MONITOR_CONFIG_PATH,
    MONITORS,
    Bounds,
    Rule,
    Settings,
    bounds_from,
    daily_z,
    evaluate,
    pairs,
    player_gaps,
    prediction_stats,
    prediction_status,
    report,
    results_status,
    win_gaps,
)

RULE = Rule(window=200, z=3.09, days=3)


def _league(days=120, per_day=8, seed=0, break_day=None):
    """A season of games: Elo's chance, a model that agrees with it closely, results drawn from
    Elo's chance. From ``break_day`` on the model is stuck at 50%."""
    rng = np.random.default_rng(seed)
    rows = []
    start = pd.Timestamp("2026-10-20")
    for d in range(days):
        for k in range(per_day):
            elo = float(np.clip(rng.normal(0.58, 0.15), 0.08, 0.92))
            model = float(np.clip(elo + rng.normal(0, 0.03), 0.05, 0.95))
            if break_day is not None and d >= break_day:
                model = 0.5
            rows.append({"game_id": f"g{d:03d}{k}", "game_date": start + timedelta(days=d),
                         "home_win_prob": model, "elo_home_win_prob": elo,
                         "home_win": int(rng.random() < elo)})  # fmt: skip
    return pd.DataFrame(rows)


def _settings(history: pd.DataFrame) -> Settings:
    s = Settings(rule=RULE)
    s.bounds = {"win": bounds_from(prediction_stats(pairs("win", history), s.days, s.min_games))}
    return s


def test_a_noisy_tie_never_alerts():
    hist = _league(seed=1)
    for seed in range(2, 6):
        season = _league(seed=seed)
        z = daily_z(win_gaps(season), RULE)
        assert not (z["z"] > RULE.z).any()
        st = evaluate({"win": season}, _settings(hist))[0]
        assert not st.alert


def test_a_flat_model_trips_the_prediction_check_within_three_game_days():
    settings = _settings(_league(seed=1))
    broken = _league(seed=7, break_day=80)
    for last in range(80, 84):
        upto = broken[broken["game_date"] <= pd.Timestamp("2026-10-20") + timedelta(days=last)]
        st = prediction_status(pairs("win", upto), settings.bounds["win"], settings.days,
                               settings.min_games)  # fmt: skip
        if st.alert:
            assert last - 80 + 1 <= 3
            assert any("spread" in p or "agreement" in p for p in st.problems)
            return
    pytest.fail("a flat model was never caught")


def test_the_results_check_counts_the_streak_and_needs_a_full_window():
    days = pd.date_range("2026-11-01", periods=60)
    gaps = pd.DataFrame({"game_id": [f"g{i}" for i in range(240)],
                         "game_date": np.repeat(days[:30], 8),
                         "gap": np.r_[np.zeros(200), np.full(40, 0.0)]})  # fmt: skip
    gaps.loc[::2, "gap"] = 0.1
    gaps.loc[1::2, "gap"] = -0.1  # mean zero
    assert not results_status(gaps, RULE).alert
    worse = gaps.copy()
    worse.loc[176:, "gap"] = 0.5  # the last 8 game days clearly worse
    st = results_status(worse, RULE)
    assert st.enough and st.alert and st.streak >= RULE.days and st.gap > 0
    short = results_status(gaps.head(150), RULE)
    assert not short.enough and not short.alert and short.games == 150


def test_player_errors_count_once_per_game():
    proj = pd.DataFrame({
        "game_id": ["a"] * 8 + ["b"],
        "game_date": [pd.Timestamp("2026-11-01")] * 9,
        "pts": [10.0] * 9, "pts_l10": [12.0] * 9, "actual_pts": [10.0] * 9,
    })  # fmt: skip
    g = player_gaps(proj, "pts")
    assert len(g) == 2 and np.allclose(g["gap"], -2.0)


def test_prediction_bounds_and_report():
    b = Bounds(corr_min=0.5, shift_lo=-0.4, shift_hi=0.4, spread_min=0.2)
    settings = Settings(rule=RULE, bounds={"win": b})
    flat = pd.DataFrame({"game_id": [f"g{i}" for i in range(30)],
                         "game_date": np.repeat(pd.date_range("2026-11-01", periods=3), 10),
                         "home_win_prob": 0.5, "elo_home_win_prob": np.linspace(0.2, 0.8, 30),
                         "home_win": np.nan})  # fmt: skip
    st = evaluate({"win": flat}, settings)[0]
    assert st.predictions.alert and not st.results.enough
    text = report([st], settings)
    assert "**" in text and "not enough graded games" in text


def test_the_saved_settings_cover_every_monitor():
    cfg = json.loads(MONITOR_CONFIG_PATH.read_text())
    s = Settings.load()
    assert set(cfg["predictions"]["bounds"]) == set(MONITORS) == set(s.bounds)
    assert s.bounds["total"].corr_min is None  # the league level is one number a day
    assert s.rule.window >= 100 and s.rule.days >= 3

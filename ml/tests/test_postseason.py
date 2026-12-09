"""Phase 19: postseason rows in the feature table, kept out of training by default, with the same
leakage rules; the series-over rule for "if necessary" games."""

import json

import numpy as np
import pandas as pd
import pytest

from synthetic import make_league
from test_no_leakage import _perturb
from tipoff.features.build import build_features
from tipoff.features.columns import FEATURE_COLUMNS, SCORE_FEATURE_COLUMNS
from tipoff.features.elo import EloParams
from tipoff.features.schemas import GameFeatures
from tipoff.ingest.nba_cdn import _series_game_number
from tipoff.models.data import load_features
from tipoff.predict.run import drop_decided_series

PARAMS = EloParams(k=15, home_adv=0, hfa_mode="rolling", carryover=0.6, mov=True)
INPUTS = [*FEATURE_COLUMNS, *SCORE_FEATURE_COLUMNS]


def with_postseason(league: dict[str, pd.DataFrame], playoff_days: int = 6):
    """Each season's last ``playoff_days`` dates become playoffs (004 ids), the date before them
    the play-in (005)."""
    out = {k: v.copy() for k, v in league.items()}
    mapping: dict[str, tuple[str, str]] = {}
    for _, grp in out["games"].groupby("season"):
        days = sorted(grp["game_date"].unique())
        po, pi = set(days[-playoff_days:]), days[-playoff_days - 1]
        for r in grp.itertuples():
            if r.game_date in po:
                mapping[r.game_id] = ("004" + r.game_id[3:], "playoffs")
            elif r.game_date == pi:
                mapping[r.game_id] = ("005" + r.game_id[3:], "playin")
    for df in out.values():
        hit = df["game_id"].isin(mapping)
        df.loc[hit, "season_type"] = df.loc[hit, "game_id"].map(lambda g: mapping[g][1])
        df.loc[hit, "game_id"] = df.loc[hit, "game_id"].map(lambda g: mapping[g][0])
    return out


def _build(league, postseason=True, upcoming=None):
    return build_features(league["games"], league["team_games"], league["player_games"],
                          upcoming=upcoming, elo_params=PARAMS,
                          postseason=postseason).set_index("game_id")  # fmt: skip


@pytest.fixture(scope="module")
def league():
    return with_postseason(make_league(seed=11))


@pytest.fixture(scope="module")
def full(league):
    return _build(league)


def test_postseason_rows_are_complete_and_leave_regular_rows_alone(league, full):
    post = full[full["season_type"] != "regular"]
    assert set(post["season_type"]) == {"playin", "playoffs"}
    assert post.index.str[:3].isin(["004", "005"]).all()
    GameFeatures.validate(full.reset_index(), lazy=True)
    assert full["season_progress"].le(1.0).all()
    regular_only = _build(league, postseason=False)
    assert (regular_only["season_type"] == "regular").all()
    pd.testing.assert_frame_equal(full[full["season_type"] == "regular"], regular_only)


def test_postseason_rows_use_only_earlier_games(league, full):
    """Perturb one playoff date's results: that date's rows don't move, later ones do."""
    post_days = sorted(full.loc[full["season_type"] == "playoffs", "game_date"].unique())
    day = post_days[len(post_days) // 2]
    out = _perturb(league, day)
    perturbed = _build(out)
    same_day = full.index[full["game_date"] == day]
    later = full.index[full["game_date"] > day]
    pd.testing.assert_frame_equal(perturbed.loc[same_day, INPUTS], full.loc[same_day, INPUTS])
    assert not np.allclose(perturbed.loc[later, INPUTS], full.loc[later, INPUTS])


def test_truncated_postseason_day_matches_the_full_build(league, full):
    """Game day: everything after D gone, D's games upcoming. D's rows equal the full build."""
    post_days = sorted(full.loc[full["season_type"] == "playoffs", "game_date"].unique())
    day = post_days[-2]
    g = league["games"]
    past = {k: v[v["game_date"] < day] for k, v in league.items()}
    upcoming = g[g["game_date"] == day][["game_id", "season", "season_type", "game_date",
                                         "home_team_id", "away_team_id", "is_neutral"]]  # fmt: skip
    trunc = _build(past, upcoming=upcoming)
    ids = upcoming["game_id"]
    pd.testing.assert_frame_equal(trunc.loc[ids, INPUTS], full.loc[ids, INPUTS])


def test_load_features_keeps_training_on_the_regular_season(tmp_path, full):
    full.reset_index().to_parquet(tmp_path / "game_features.parquet", index=False)
    (tmp_path / "game_features.meta.json").write_text(json.dumps({"features_hash": "x"}))
    default, _ = load_features(tmp_path)
    everything, _ = load_features(tmp_path, postseason=True)
    assert (default["season_type"] == "regular").all()
    assert len(everything) == len(full) > len(default)


def test_a_finished_series_drops_its_if_necessary_games():
    bos, nyk, mia, chi = 1, 2, 3, 4
    hist = pd.DataFrame([
        # BOS 4-1 over NYK: over. MIA 3-3 CHI: game 7 still on.
        *[dict(game_id=f"00425000{i}", season="2025-26", home_team_id=bos, away_team_id=nyk,
               home_win=i != 2) for i in range(1, 6)],
        *[dict(game_id=f"00425001{i}", season="2025-26", home_team_id=mia, away_team_id=chi,
               home_win=i % 2 == 0) for i in range(6)],
        # Last postseason's BOS-NYK series doesn't count.
        *[dict(game_id=f"00424000{i}", season="2024-25", home_team_id=nyk, away_team_id=bos,
               home_win=True) for i in range(4)],
    ])  # fmt: skip
    sched = pd.DataFrame([
        dict(game_id="0042500006", season="2025-26", home_team_id=nyk, away_team_id=bos),
        dict(game_id="0042500017", season="2025-26", home_team_id=mia, away_team_id=chi),
        dict(game_id="0052500001", season="2025-26", home_team_id=bos, away_team_id=nyk),
        dict(game_id="0022500001", season="2025-26", home_team_id=bos, away_team_id=nyk),
    ])  # fmt: skip
    kept = drop_decided_series(sched, hist)
    assert list(kept["game_id"]) == ["0042500017", "0052500001", "0022500001"]
    assert drop_decided_series(sched.iloc[:0], hist).empty


def test_series_game_number():
    assert _series_game_number("Game 3") == 3
    assert _series_game_number(7) == 7
    assert _series_game_number("") is None
    assert _series_game_number(None) is None

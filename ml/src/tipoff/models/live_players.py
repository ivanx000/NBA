"""Phase 22: live player lines. A projected player's final points, rebounds and assists during a
game, from his line so far, the game state and his pregame projection.

The model predicts what's **left** (final - so far) for each stat; the projected final is so far
plus that, and the 80% range comes from quantile models of what's left. Training rows are each
projected player's line at every whole minute of play (``ingest/pbp_players.py``), weighed so
every player-game counts the same.

The pregame projection is the starting point. For 2019-20..2025-26 it's out of time: the player
recipe fit once per season on every earlier season (the top 8 per team by projected minutes among
the players who played, as Phase 21's history does); at game time, the published projection.

Splits as Phase 20: train 2019-20..2023-24, validate 2024-25, test 2025-26 once.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from tipoff.config import DATA_DIR

LIVE_PLAYERS_DIR = DATA_DIR / "live_players"
PREGAME_PATH = LIVE_PLAYERS_DIR / "pregame.parquet"
TRAIN_SEASONS = ("2019-20", "2020-21", "2021-22", "2022-23", "2023-24")
VALID_SEASON = "2024-25"
TEST_SEASON = "2025-26"
STATS = ("pts", "reb", "ast")
REGULATION = 2880.0
ALPHAS = (0.1, 0.9)


# --- the pregame starting point ------------------------------------------------------------


def compute_pregame(seasons: tuple[str, ...]) -> pd.DataFrame:
    """Out-of-time pregame projections: per season, the player recipe fit on every earlier
    season. Columns game_id, player_id, team_id, season, proj_minutes, proj_pts, proj_reb,
    proj_ast."""
    from tipoff.features.players import FEATURE_COLUMNS
    from tipoff.models.players import STATS as PSTATS
    from tipoff.models.players import from_config, load_config, load_player_features
    from tipoff.predict.players import top_players

    cfg = load_config()
    df, _ = load_player_features()
    out = []
    for season in seasons:
        past = df[(df["season"] < season) & df["played"] & df["in_scope"]]
        now = df[(df["season"] == season) & df["played"] & df["in_scope"]]
        if now.empty:
            continue
        model = from_config(cfg).fit(past[FEATURE_COLUMNS], past[["minutes", *PSTATS]])
        top = top_players(now, model.predict(now[FEATURE_COLUMNS]))
        out.append(pd.DataFrame({
            "game_id": top["game_id"].to_numpy(), "player_id": top["player_id"].to_numpy(),
            "team_id": top["team_id"].to_numpy(), "season": season,
            **{f"proj_{c}": top[f"proj_{c}"].to_numpy() for c in ("minutes", *PSTATS)},
        }))  # fmt: skip
    return pd.concat(out, ignore_index=True)


def load_pregame(refresh: bool = False,
                 seasons: tuple[str, ...] = (*TRAIN_SEASONS, VALID_SEASON, TEST_SEASON)
                 ) -> pd.DataFrame:  # fmt: skip
    if PREGAME_PATH.exists() and not refresh:
        return pd.read_parquet(PREGAME_PATH)
    LIVE_PLAYERS_DIR.mkdir(parents=True, exist_ok=True)
    d = compute_pregame(seasons)
    d.to_parquet(PREGAME_PATH, index=False)
    return d


# --- rows and inputs -----------------------------------------------------------------------


def game_margins(lines: pd.DataFrame, seasons: list[str]) -> pd.DataFrame:
    """Each grid row's game state from the staged game play-by-play: seconds left (regulation
    counts down from 2,880; in overtime what's left of the period), overtime, and the home margin.
    Columns game_id, elapsed, seconds_left, overtime, home_margin."""
    from tipoff.ingest.pbp import load_pbp

    pbp = load_pbp(seasons)
    pbp = pbp[pbp["game_id"].isin(lines["game_id"].unique())]
    keys = lines[["game_id", "elapsed"]].drop_duplicates().sort_values(["game_id", "elapsed"])
    pbp = pbp.sort_values(["game_id", "elapsed"])
    m = pd.merge_asof(keys.sort_values("elapsed"), pbp[["game_id", "elapsed", "home_score",
                      "away_score", "period"]].sort_values("elapsed"), on="elapsed",
                      by="game_id", direction="backward")  # fmt: skip
    m["home_margin"] = (m["home_score"] - m["away_score"]).fillna(0.0)
    m["period"] = m["period"].fillna(1)
    reg = np.clip(REGULATION - m["elapsed"], 0, None)
    ot_left = 300.0 - ((m["elapsed"] - REGULATION) % 300.0)
    m["overtime"] = (m["elapsed"] >= REGULATION).astype(float)
    m["seconds_left"] = np.where(m["overtime"] > 0, ot_left, reg)
    return m[["game_id", "elapsed", "seconds_left", "overtime", "home_margin"]]


def training_rows(lines: pd.DataFrame, pregame: pd.DataFrame, state: pd.DataFrame,
                  games: pd.DataFrame) -> pd.DataFrame:  # fmt: skip
    """Projected players' grid rows with their pregame projection, the game state from their
    side, and what's left of each stat. ``games``: game_id, home_team_id, season."""
    df = lines.merge(pregame, on=["game_id", "player_id", "team_id"], how="inner")
    df = df.merge(state, on=["game_id", "elapsed"], how="left")
    home = df["game_id"].map(games.set_index("game_id")["home_team_id"])
    df["margin"] = np.where(df["team_id"] == home, df["home_margin"], -df["home_margin"])
    for s in STATS:
        df[f"left_{s}"] = df[f"final_{s}"] - df[s]
    df["weight"] = 1.0 / df.groupby(["game_id", "player_id"])["elapsed"].transform("size")
    return df


def model_inputs(df: pd.DataFrame) -> pd.DataFrame:
    """The model's columns from a player's state (usable live)."""
    t = df["seconds_left"].to_numpy(float)
    ot = df["overtime"].to_numpy(float)
    share = np.where(ot > 0, 0.0, np.clip(t / REGULATION, 0, 1))
    mins_left_proj = np.clip(df["proj_minutes"] - df["minutes"], 0, None)
    out = {
        "seconds_left": t, "share_left": share, "overtime": ot,
        "margin": df["margin"].to_numpy(float), "abs_margin": np.abs(df["margin"].to_numpy(float)),
        "minutes": df["minutes"].to_numpy(float), "pf": df["pf"].to_numpy(float),
        "on_floor": df["on_floor"].astype(float).to_numpy(),
        "proj_minutes": df["proj_minutes"].to_numpy(float),
        "proj_minutes_left": mins_left_proj.to_numpy(float),
    }  # fmt: skip
    for s in STATS:
        rate = df[f"proj_{s}"] / df["proj_minutes"].clip(lower=1.0)
        out[s] = df[s].to_numpy(float)
        out[f"proj_{s}"] = df[f"proj_{s}"].to_numpy(float)
        out[f"{s}_rate_pregame"] = rate.to_numpy(float)
        out[f"{s}_naive_left"] = (rate * mins_left_proj).to_numpy(float)
    return pd.DataFrame(out, index=df.index)


# --- baselines and the model ---------------------------------------------------------------


def baseline_final(df: pd.DataFrame, kind: str, stat: str) -> np.ndarray:
    """``pregame``: the pregame projection, never moving (at least what he already has);
    ``rate``: so far plus the pregame per-minute rate for the projected minutes left."""
    so_far = df[stat].to_numpy(float)
    if kind == "pregame":
        return np.maximum(df[f"proj_{stat}"].to_numpy(float), so_far)
    x = model_inputs(df)
    return so_far + x[f"{stat}_naive_left"].to_numpy()


@dataclass
class LivePlayerModel:
    kind: str  # "lgbm" or "ridge"
    params: dict[str, Any] = field(default_factory=dict)
    models: dict[str, Any] = field(default_factory=dict)
    quantiles: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    # Range correction per stat: each range's width around the projection, scaled (Phase 22: an
    # additive conformal correction can't narrow ranges on whole-number stats, see calibrate).
    scale: dict[str, float] = field(default_factory=dict)
    version: str = "live-player-v1"

    def _point(self):
        if self.kind == "ridge":
            from sklearn.linear_model import Ridge
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler

            return make_pipeline(StandardScaler(), Ridge(alpha=self.params.get("alpha", 1.0)))
        from lightgbm import LGBMRegressor

        base = {"n_estimators": 400, "learning_rate": 0.05, "num_leaves": 31,
                "min_child_samples": 200, "verbose": -1}  # fmt: skip
        return LGBMRegressor(**{**base, **self.params})

    def fit(self, rows: pd.DataFrame, ranges: bool = True) -> LivePlayerModel:
        """Point models for what's left of each stat; with ``ranges``, the 10% and 90% quantile
        models too (selection compares point models only)."""
        from lightgbm import LGBMRegressor

        X = model_inputs(rows)
        w = rows["weight"].to_numpy(float)
        w = w * len(w) / w.sum()
        for s in STATS:
            y = rows[f"left_{s}"].to_numpy(float)
            self.models[s] = self._point().fit(X, y, **self._w(w))
            if not ranges:
                continue
            self.quantiles[s] = tuple(
                LGBMRegressor(objective="quantile", alpha=a, n_estimators=300, learning_rate=0.05,
                              num_leaves=31, min_child_samples=200, verbose=-1).fit(
                                  X, y, sample_weight=w)
                for a in ALPHAS
            )  # fmt: skip
        return self

    def _w(self, w: np.ndarray) -> dict:
        if self.kind == "ridge":
            return {"ridge__sample_weight": w}
        return {"sample_weight": w}

    def predict(self, rows: pd.DataFrame) -> pd.DataFrame:
        """Projected final per stat with its 80% range (``pts``, ``pts_lo``, ``pts_hi``); never
        below what the player already has."""
        X = model_inputs(rows)
        out = pd.DataFrame(index=rows.index)
        for s in STATS:
            so_far = rows[s].to_numpy(float)
            left = np.clip(self.models[s].predict(X), 0, None)
            out[s] = so_far + left
            if s not in self.quantiles:
                continue
            lo, hi = self._raw_range(X, s, left)
            f = self.scale.get(s, 1.0)
            out[f"{s}_lo"] = so_far + np.clip(left - f * (left - lo), 0, None)
            out[f"{s}_hi"] = so_far + left + f * (hi - left)
        return out

    def _raw_range(self, X: pd.DataFrame, s: str, left: np.ndarray):
        """The quantile models' range of what's left, holding the projection."""
        lo_m, hi_m = self.quantiles[s]
        lo = np.minimum(np.clip(lo_m.predict(X), 0, None), left)
        hi = np.maximum(np.clip(hi_m.predict(X), 0, None), left)
        return lo, hi

    def calibrate(self, rows: pd.DataFrame) -> dict[str, float]:
        """Scale each stat's ranges on rows the models didn't train on: the narrowest scale whose
        ranges, rounded as the site shows them, hold the final line at least 80% of the time
        (each player-game weighing the same). Stats are whole numbers and late in a game many
        players add nothing, so a final line often sits exactly on the low end: an additive
        conformal correction then comes out 0 and can't narrow anything."""
        self.scale = {s: 1.0 for s in STATS}
        p = self.predict(rows)
        w = rows["weight"].to_numpy(float)
        for s in STATS:
            so_far, point = rows[s].to_numpy(float), p[s].to_numpy()
            left = point - so_far
            lo, hi = p[f"{s}_lo"].to_numpy() - so_far, p[f"{s}_hi"].to_numpy() - so_far
            y = rows[f"final_{s}"].to_numpy(float)
            best = SCALES[-1]
            for f in SCALES:
                cov = covered(y, so_far + np.clip(left - f * (left - lo), 0, None),
                              so_far + left + f * (hi - left), w)  # fmt: skip
                if cov >= COVERAGE:
                    best = f
                    break
            self.scale[s] = float(best)
        return self.scale


COVERAGE = 0.8
SCALES = np.round(np.arange(0.2, 2.01, 0.02), 2)


def shown(x: np.ndarray) -> np.ndarray:
    """A range end as the site shows it (JavaScript's Math.round)."""
    return np.floor(np.asarray(x, float) + 0.5)


def covered(y: np.ndarray, lo: np.ndarray, hi: np.ndarray, w: np.ndarray) -> float:
    """Weighted share of final lines inside their range as shown (ends included)."""
    return float(np.average((y >= shown(lo)) & (y <= shown(hi)), weights=w))


# --- grading -------------------------------------------------------------------------------


def grade(
    rows: pd.DataFrame,
    finals: dict[str, np.ndarray],
    ranges: dict[str, tuple[np.ndarray, np.ndarray]] | None = None,
) -> dict[str, float]:
    """Mean absolute error of the projected final per stat (each player-game weighing the same),
    and the share of the 80% ranges, rounded as the site shows them, that held the final line."""
    w = rows["weight"].to_numpy(float)
    out = {}
    for s in STATS:
        err = np.abs(finals[s] - rows[f"final_{s}"].to_numpy(float))
        out[f"{s}_mae"] = float(np.average(err, weights=w))
        if ranges:
            lo, hi = ranges[s]
            out[f"{s}_cover"] = covered(rows[f"final_{s}"].to_numpy(float), lo, hi, w)
    return out


def by_minute(rows: pd.DataFrame, finals: dict[str, np.ndarray], step: int = 12) -> pd.DataFrame:
    """MAE per stat by stretch of the game (minutes 0-12, 12-24, ...; overtime pooled)."""
    minute = (rows["elapsed"].to_numpy() // 60).astype(int)
    band = np.where(rows["overtime"].to_numpy() > 0, "overtime",
                    [f"{(m // step) * step}-{(m // step + 1) * step}" for m in minute])  # fmt: skip
    out = []

    def order(x: str) -> tuple:
        return (x == "overtime", int(x.split("-")[0]) if x[0].isdigit() else 0)

    for b in sorted(set(band), key=order):
        m = band == b
        row = {"minutes": b, "rows": int(m.sum())}
        for s in STATS:
            err = np.abs(finals[s][m] - rows[f"final_{s}"].to_numpy(float)[m])
            row[s] = float(np.average(err, weights=rows["weight"].to_numpy(float)[m]))
        out.append(row)
    return pd.DataFrame(out)

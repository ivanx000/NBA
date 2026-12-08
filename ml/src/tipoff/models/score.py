"""Projected score (Phase 18): two regression models, the home margin and the total points.

home points = (total + margin) / 2, away points = (total - margin) / 2.

Kinds, for either target:
- ``anchored``: ``y = a * anchor + b + w . z``, a ridge with the penalty on the adjustments ``w``
  only, like the win model (game_outcome.Anchor). The anchor is Elo's rating gap in points for the
  margin and the league's recent scoring level for the total; ``z`` are standardized inputs
  (ANCHOR_FEATURES for the margin, TOTAL_FEATURES for the total). Closed form.
- ``ridge``: a plain ridge on every input (both feature sets), standardized.
- ``lgbm``: a LightGBM regressor on every input.

Baselines: ``even`` (margin 0), ``home`` (the training mean), ``elo`` (anchored with no
adjustments: a line in Elo's rating gap), ``level`` (the league's scoring level as is) and
``last_season`` (the previous season's mean total).

``sigma`` is the spread of the errors, set from out-of-time residuals at selection, for an 80%
range (``Z80 * sigma``) and the margin's implied win chance ``Phi(margin / sigma)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from tipoff.features.columns import (
    ANCHOR_FEATURES,
    FEATURE_COLUMNS,
    SCORE_FEATURE_COLUMNS,
    TOTAL_FEATURES,
)
from tipoff.models.baselines import SEED

TARGETS = {"margin": "home_margin", "total": "total_pts"}
ANCHORS = {"margin": "elo_diff", "total": "league_total_pts"}
ADJUSTMENTS = {"margin": ANCHOR_FEATURES, "total": TOTAL_FEATURES}
ALL_INPUTS = [*FEATURE_COLUMNS, *SCORE_FEATURE_COLUMNS]
KINDS = ("anchored", "ridge", "lgbm")
BASELINES = {"margin": ("even", "home", "elo"), "total": ("level", "last_season")}
Z80 = float(norm.ppf(0.9))  # half-width of an 80% range, in sigmas
EVEN_BELOW = 1.0  # margins under this many points show as "Even" on the site


def lgbm_regressor(params: dict[str, Any]) -> lgb.LGBMRegressor:
    return lgb.LGBMRegressor(
        objective="regression",
        random_state=SEED,
        deterministic=True,
        force_row_wise=True,
        n_jobs=4,
        verbose=-1,
        **params,
    )


@dataclass
class ScoreModel:
    """One target's model. ``target`` is "margin" or "total"."""

    target: str
    kind: str
    lam: float = 1000.0  # anchored: penalty on the adjustments
    alpha: float = 100.0  # ridge
    lgbm_params: dict[str, Any] = field(default_factory=dict)
    sigma: float | None = None
    # fitted
    imputer: SimpleImputer | None = None
    scaler: StandardScaler | None = None
    a: float = 0.0
    b: float = 0.0
    coef: np.ndarray | None = None
    pipe: Pipeline | None = None
    gbm: lgb.LGBMRegressor | None = None
    mean: float = 0.0

    @property
    def features(self) -> list[str]:
        if self.kind == "anchored":
            return list(ADJUSTMENTS[self.target])
        return [] if self.kind in BASELINES[self.target] else list(ALL_INPUTS)

    def _z(self, X: pd.DataFrame) -> np.ndarray:
        assert self.imputer is not None and self.scaler is not None
        return self.scaler.transform(self.imputer.transform(X[self.features]))

    def fit(self, X: pd.DataFrame, y: pd.Series | np.ndarray) -> ScoreModel:
        t = np.asarray(y, dtype=float)
        self.mean = float(t.mean())
        if self.kind in ("even", "home", "level", "last_season"):
            return self
        if self.kind in ("elo", "anchored"):
            e = X[ANCHORS[self.target]].to_numpy(dtype=float)
            if self.kind == "elo":
                self.a, self.b = (float(v) for v in np.polyfit(e, t, 1))
                return self
            # Imputer and scaler are fit on training rows only (leakage rule 5).
            self.imputer = SimpleImputer(strategy="median").fit(X[self.features])
            self.scaler = StandardScaler().fit(self.imputer.transform(X[self.features]))
            z = self._z(X)
            design = np.column_stack([e, np.ones(len(e)), z])
            pen = np.r_[0.0, 0.0, np.full(z.shape[1], self.lam)]
            theta = np.linalg.solve(design.T @ design + np.diag(pen), design.T @ t)
            self.a, self.b, self.coef = float(theta[0]), float(theta[1]), theta[2:]
            return self
        if self.kind == "ridge":
            self.pipe = Pipeline(
                [
                    ("impute", SimpleImputer(strategy="median")),
                    ("scale", StandardScaler()),
                    ("ridge", Ridge(alpha=self.alpha)),
                ]
            ).fit(X[self.features], t)
            return self
        if self.kind == "lgbm":
            self.gbm = lgbm_regressor(self.lgbm_params).fit(X[self.features], t)
            return self
        raise ValueError(self.kind)

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        n = len(X)
        if self.kind == "even":
            return np.zeros(n)
        if self.kind == "home":
            return np.full(n, self.mean)
        if self.kind == "level":
            return X["league_total_pts"].to_numpy(dtype=float)
        if self.kind == "last_season":
            return X["last_season_total"].to_numpy(dtype=float)
        if self.kind == "elo":
            return self.a * X[ANCHORS[self.target]].to_numpy(dtype=float) + self.b
        if self.kind == "anchored":
            assert self.coef is not None
            e = X[ANCHORS[self.target]].to_numpy(dtype=float)
            return self.a * e + self.b + self._z(X) @ self.coef
        if self.kind == "ridge":
            assert self.pipe is not None
            return self.pipe.predict(X[self.features])
        assert self.gbm is not None
        return self.gbm.predict(X[self.features])

    def describe(self) -> dict[str, Any]:
        out: dict[str, Any] = {"kind": self.kind, "sigma": self.sigma}
        if self.kind == "anchored":
            out |= {"lambda": self.lam, "anchor": ANCHORS[self.target]}
        if self.kind == "ridge":
            out["alpha"] = self.alpha
        if self.kind == "lgbm":
            out["lgbm_params"] = self.lgbm_params
        return out


def add_last_season_total(df: pd.DataFrame) -> pd.DataFrame:
    """The previous regular season's mean total for each row (a baseline input, known before the
    season starts)."""
    means = df[df["played"]].groupby("season")["total_pts"].mean()
    prev = {s: means.get(f"{int(s[:4]) - 1}-{int(s[:4]) % 100:02d}") for s in df["season"].unique()}
    return df.assign(last_season_total=df["season"].map(prev).astype(float))


@dataclass
class ScorePair:
    """The margin and total models together, as the projected score."""

    margin: ScoreModel
    total: ScoreModel
    # The Elo-margin baseline, fit on the same rows, published beside the model for /performance.
    elo: ScoreModel | None = None

    def fit(self, X: pd.DataFrame, y_margin, y_total) -> ScorePair:
        self.margin.fit(X, y_margin)
        self.total.fit(X, y_total)
        self.elo = ScoreModel("margin", "elo").fit(X, y_margin)
        return self

    def predict(self, X: pd.DataFrame) -> pd.DataFrame:
        m, t = self.margin.predict(X), self.total.predict(X)
        sm = self.margin.sigma or 0.0
        st = self.total.sigma or 0.0
        out = pd.DataFrame(
            {
                "margin": m,
                "total": t,
                "home_pts": (t + m) / 2,
                "away_pts": (t - m) / 2,
                "margin_lo": m - Z80 * sm,
                "margin_hi": m + Z80 * sm,
                "total_lo": t - Z80 * st,
                "total_hi": t + Z80 * st,
            },
            index=X.index,
        )
        if sm:
            out["margin_win_prob"] = norm.cdf(m / sm)
        if self.elo is not None:
            out["elo_margin"] = self.elo.predict(X)
        out["level_total"] = X["league_total_pts"].to_numpy(dtype=float)
        return out


def score_metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    e = np.asarray(y, dtype=float) - np.asarray(pred, dtype=float)
    return {
        "mae": float(np.mean(np.abs(e))),
        "rmse": float(np.sqrt(np.mean(e**2))),
        "bias": float(np.mean(-e)),
    }

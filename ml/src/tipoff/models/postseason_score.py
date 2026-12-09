"""Phase 19: the projected score on the postseason (play-in and playoffs).

The score champion (``models/score.py``) trains on the regular season. Postseason games are
slower and lower-scoring: on past postseasons its total ran about 9 points high and its 80% ranges
were too narrow. Two adjustments, applied on top of the champion's prediction (the pickled
``ScorePair`` is unchanged), each with an adoption rule fixed before looking:

- **Total offset:** add the mean miss of the total (real minus projected) over earlier
  postseasons. Adopted if it lowers the pooled total RMSE by at least ``ADOPT_OFFSET``.
- **Postseason ranges:** the margin's and total's sigma from earlier postseasons' misses (after the
  offset, if adopted) instead of the regular season's. Adopted per target if its pooled 80% range
  coverage lands closer to 80%.

``validate`` runs them walk-forward over the 2016-17..2024-25 postseasons (for season S: the
champion recipe fit on every regular-season game through S; each adjustment estimated from the
postseasons before S, from the third season on, the first two being the warm-up), then estimates
the final adjustment from all nine and writes ``ml/config/postseason_score.json``.
``final_test`` is the one-time 2025-26 postseason test.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import mlflow
import numpy as np
import pandas as pd
from scipy.stats import norm

from tipoff.config import CONFIG_DIR, REPORTS_DIR, TEST_SEASON
from tipoff.models.data import load_features
from tipoff.models.final import TestAlreadyRunError
from tipoff.models.postseason import VALID_SEASONS, _split_types
from tipoff.models.score import Z80, score_metrics
from tipoff.models.train_baselines import setup_mlflow
from tipoff.models.train_score import (
    EXPERIMENT,
    _bootstrap_rmse_gap,
    champion_pair,
    load_score_config,
)

CONFIG_PATH = CONFIG_DIR / "postseason_score.json"
MARKER_PATH = REPORTS_DIR / f"test_postseason_score_{TEST_SEASON}.json"
MIN_PRIOR_SEASONS = 2
ADOPT_OFFSET = 0.1  # points of pooled total RMSE the offset must save


@dataclass
class PostseasonScoreAdjust:
    """What changes for a postseason game: the total moves by ``total_offset``; the ranges use
    the postseason sigmas where set (else the champion's, shifted with the total)."""

    total_offset: float = 0.0
    margin_sigma: float | None = None
    total_sigma: float | None = None

    def apply(self, pred: pd.DataFrame) -> pd.DataFrame:
        out = pred.copy()
        m = out["margin"].to_numpy(dtype=float)
        t = out["total"].to_numpy(dtype=float) + self.total_offset
        out["total"] = t
        out["home_pts"], out["away_pts"] = (t + m) / 2, (t - m) / 2
        if self.margin_sigma:
            out["margin_lo"] = m - Z80 * self.margin_sigma
            out["margin_hi"] = m + Z80 * self.margin_sigma
            out["margin_win_prob"] = norm.cdf(m / self.margin_sigma)
        if self.total_sigma:
            out["total_lo"] = t - Z80 * self.total_sigma
            out["total_hi"] = t + Z80 * self.total_sigma
        else:
            out["total_lo"] = out["total_lo"] + self.total_offset
            out["total_hi"] = out["total_hi"] + self.total_offset
        return out


def season_predictions(cfg: dict[str, Any], regular: pd.DataFrame, post: pd.DataFrame,
                       season: str) -> pd.DataFrame:  # fmt: skip
    """The score champion's recipe fit on the regular seasons through ``season``, predicting its
    postseason games (no adjustment)."""
    fit = regular[regular["season"] <= season]
    rows = post[post["season"] == season].set_index("game_id")
    pair = champion_pair(cfg).fit(fit, fit["home_margin"], fit["total_pts"])
    pred = pair.predict(rows)
    out = pred.assign(season=season, season_type=rows["season_type"],
                      y_margin=rows["home_margin"], y_total=rows["total_pts"])  # fmt: skip
    return out.reset_index()


def _rmse(e: pd.Series) -> float:
    return float(np.sqrt(np.mean(np.square(e))))


def estimate(prior: pd.DataFrame, offset: bool, ranges: tuple[str, ...]) -> PostseasonScoreAdjust:
    """The adjustment estimated from ``prior`` postseasons' predictions."""
    off = float((prior["y_total"] - prior["total"]).mean()) if offset else 0.0
    return PostseasonScoreAdjust(
        total_offset=off,
        margin_sigma=_rmse(prior["y_margin"] - prior["margin"]) if "margin" in ranges else None,
        total_sigma=_rmse(prior["y_total"] - prior["total"] - off) if "total" in ranges else None,
    )


def walk_forward(preds: pd.DataFrame, offset: bool, ranges: tuple[str, ...]) -> pd.DataFrame:
    """Each season adjusted by the earlier ones (unadjusted before ``MIN_PRIOR_SEASONS``)."""
    out = []
    for s in VALID_SEASONS:
        now = preds[preds["season"] == s]
        prior = preds[preds["season"] < s]
        if prior["season"].nunique() >= MIN_PRIOR_SEASONS:
            now = estimate(prior, offset, ranges).apply(now)
        out.append(now)
    return pd.concat(out, ignore_index=True)


def coverage(p: pd.DataFrame, target: str) -> float:
    y = p[f"y_{target}"]
    return float(((y >= p[f"{target}_lo"]) & (y <= p[f"{target}_hi"])).mean())


def _summary(p: pd.DataFrame) -> dict[str, float]:
    team = np.concatenate([(p["y_total"] + p["y_margin"]) / 2 - p["home_pts"],
                           (p["y_total"] - p["y_margin"]) / 2 - p["away_pts"]])  # fmt: skip
    return {
        "margin_rmse": score_metrics(p["y_margin"], p["margin"])["rmse"],
        "elo_margin_rmse": score_metrics(p["y_margin"], p["elo_margin"])["rmse"],
        "total_rmse": score_metrics(p["y_total"], p["total"])["rmse"],
        "total_mae": score_metrics(p["y_total"], p["total"])["mae"],
        "total_bias": score_metrics(p["y_total"], p["total"])["bias"],
        "level_total_rmse": score_metrics(p["y_total"], p["level_total"])["rmse"],
        "points_mae": float(np.mean(np.abs(team))),
        "margin_coverage": coverage(p, "margin"),
        "total_coverage": coverage(p, "total"),
    }


def _row(name: str, s: dict[str, float]) -> str:
    return (
        f"| {name} | {s['margin_rmse']:.2f} | {s['total_rmse']:.2f} | {s['total_bias']:+.2f} "
        f"| {s['points_mae']:.2f} | {s['margin_coverage']:.1%} | {s['total_coverage']:.1%} |"
    )


HEADER = ("| Projection | Margin RMSE | Total RMSE | Total bias (projected - real) | Points MAE "
          "| Margin in 80% "
          "| Total in 80% |\n|---|---|---|---|---|---|---|")  # fmt: skip


def validate(log_to_mlflow: bool = True) -> dict[str, Any]:
    cfg = load_score_config()
    df, feat_meta = load_features(postseason=True)
    regular, post = _split_types(df)
    preds = pd.concat([season_predictions(cfg, regular, post, s) for s in VALID_SEASONS],
                      ignore_index=True)  # fmt: skip
    applies = lambda p: p[p["season"] >= VALID_SEASONS[MIN_PRIOR_SEASONS]]  # noqa: E731

    plain = applies(preds)
    with_offset = applies(walk_forward(preds, offset=True, ranges=()))
    saved = _summary(plain)["total_rmse"] - _summary(with_offset)["total_rmse"]
    adopt_offset = saved >= ADOPT_OFFSET
    base = with_offset if adopt_offset else plain
    widened = applies(walk_forward(preds, offset=adopt_offset, ranges=("margin", "total")))
    ranges = tuple(
        t for t in ("margin", "total")
        if abs(coverage(widened, t) - 0.8) < abs(coverage(base, t) - 0.8)
    )  # fmt: skip
    chosen = applies(walk_forward(preds, offset=adopt_offset, ranges=ranges))
    final = estimate(preds, adopt_offset, ranges)

    s_plain, s_offset, s_wide, s_chosen = map(_summary, (plain, with_offset, widened, chosen))
    s_all = _summary(preds)
    seasons = f"{VALID_SEASONS[MIN_PRIOR_SEASONS]}..{VALID_SEASONS[-1]}"
    choice = {
        **asdict(final),
        "offset_adopted": adopt_offset,
        "postseason_ranges": list(ranges),
        "selected_on": f"walk-forward {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons",
        "n_games": len(preds),
        "checks": {"seasons": seasons, "plain": s_plain, "offset": s_offset,
                   "postseason_ranges": s_wide, "chosen": s_chosen},
        "features_hash": feat_meta["features_hash"],
    }  # fmt: skip
    CONFIG_PATH.write_text(json.dumps(choice, indent=2) + "\n")

    by_season = preds.groupby("season").apply(
        lambda g: pd.Series({"games": len(g), "real": g["y_total"].mean(),
                             "projected": g["total"].mean(), "level": g["level_total"].mean()}),
        include_groups=False,
    )  # fmt: skip
    season_md = "\n".join(f"| {s} | {int(r.games)} | {r.real:.1f} | {r.projected:.1f} "
                          f"| {r.level:.1f} |" for s, r in by_season.iterrows())  # fmt: skip
    report = REPORTS_DIR / "postseason_score_validation.md"
    report.write_text(
        f"# Projected score on the postseason (Phase 19)\n\n"
        f"The score champion's recipe fit on every regular-season game through each season, "
        f"then that season's play-in and playoff games predicted: {len(preds)} games, "
        f"{VALID_SEASONS[0]}..{VALID_SEASONS[-1]}. Elo margin RMSE "
        f"{s_all['elo_margin_rmse']:.2f}, model {s_all['margin_rmse']:.2f}; league level total "
        f"RMSE {s_all['level_total_rmse']:.2f}, model {s_all['total_rmse']:.2f} (bias "
        f"{s_all['total_bias']:+.2f}: projected minus real).\n\n"
        f"## Mean total by postseason\n\n| Season | Games | Real | Projected | League level |\n"
        f"|---|---|---|---|---|\n{season_md}\n\n"
        f"## The adjustments, walk-forward on {seasons}\n\n{HEADER}\n"
        f"{_row('Champion as is', s_plain)}\n{_row('+ total offset', s_offset)}\n"
        f"{_row('+ postseason ranges', s_wide)}\n{_row('**Chosen**', s_chosen)}\n\n"
        f"Rules, fixed beforehand: the offset if it saves at least {ADOPT_OFFSET} points of total "
        f"RMSE (**{'adopted' if adopt_offset else 'not adopted'}**); postseason ranges per "
        f"target if their coverage lands closer to 80% (**{', '.join(ranges) or 'neither'}**).\n\n"
        f"Final adjustment, from all {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons: total "
        f"offset {final.total_offset:+.2f}, margin sigma "
        f"{final.margin_sigma or cfg['margin']['sigma']:.2f}, total sigma "
        f"{final.total_sigma or cfg['total']['sigma']:.2f}.\n"
    )
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name="phase19: postseason score walk-forward"):
            mlflow.set_tags({"kind": "backtest", "phase": "19"})
            mlflow.log_params({"offset_adopted": adopt_offset, "ranges": ",".join(ranges),
                               "total_offset": final.total_offset,
                               "features_hash": feat_meta["features_hash"]})  # fmt: skip
            for name, s in (("plain", s_plain), ("offset", s_offset), ("chosen", s_chosen)):
                mlflow.log_metrics({f"post_{name}_{k}": v for k, v in s.items()})
            mlflow.log_artifact(str(report))
            mlflow.log_artifact(str(CONFIG_PATH))
    return {"choice": choice, "plain": s_plain, "offset": s_offset, "widened": s_wide,
            "chosen": s_chosen, "all": s_all, "by_season": by_season}  # fmt: skip


def load_adjustment() -> PostseasonScoreAdjust:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError("Run `tipoff evaluate --postseason --score` first.")
    c = json.loads(CONFIG_PATH.read_text())
    return PostseasonScoreAdjust(c["total_offset"], c["margin_sigma"], c["total_sigma"])


def final_test(force: bool = False, log_to_mlflow: bool = True) -> dict[str, Any]:
    """The one-time 2025-26 postseason test of the projected score, with the chosen adjustment."""
    if MARKER_PATH.exists() and not force:
        raise TestAlreadyRunError(
            f"The {TEST_SEASON} postseason score test already ran ({MARKER_PATH.name}). "
            "Pass --force-retest only for a new major version."
        )
    adjust = load_adjustment()
    cfg = load_score_config()
    df, feat_meta = load_features(postseason=True)
    regular, post = _split_types(df)
    raw = season_predictions(cfg, regular, post, TEST_SEASON)
    adj = adjust.apply(raw)
    s_raw, s_adj = _summary(raw), _summary(adj)
    y = adj["y_total"].to_numpy(dtype=float)
    gap_level = _bootstrap_rmse_gap(y, adj["total"].to_numpy(), adj["level_total"].to_numpy())
    gap_raw = _bootstrap_rmse_gap(y, adj["total"].to_numpy(), raw["total"].to_numpy())
    ym = adj["y_margin"].to_numpy(dtype=float)
    gap_elo = _bootstrap_rmse_gap(ym, adj["margin"].to_numpy(), adj["elo_margin"].to_numpy())

    (REPORTS_DIR / f"test_postseason_score_{TEST_SEASON}.md").write_text(
        f"# Projected score, postseason test: {TEST_SEASON}\n\n"
        f"Run once. The score champion's recipe fit on every regular-season game through "
        f"{TEST_SEASON}, the adjustment chosen on the {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} "
        f"postseasons (total offset {adjust.total_offset:+.2f}), then every {TEST_SEASON} play-in "
        f"and playoff game ({len(adj)}).\n\n{HEADER}\n{_row('Champion as is', s_raw)}\n"
        f"{_row('**With the adjustment**', s_adj)}\n\n"
        f"Baselines: Elo margin RMSE {s_adj['elo_margin_rmse']:.2f}; league level total RMSE "
        f"{s_adj['level_total_rmse']:.2f}. Paired bootstrap (95%) of the RMSE gap: margin minus "
        f"Elo {gap_elo[0]:+.2f}..{gap_elo[1]:+.2f}; adjusted total minus league level "
        f"{gap_level[0]:+.2f}..{gap_level[1]:+.2f}; adjusted minus unadjusted total "
        f"{gap_raw[0]:+.2f}..{gap_raw[1]:+.2f}.\n"
    )
    result = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "test_season": TEST_SEASON,
        "n_games": len(adj),
        "adjustment": asdict(adjust),
        "unadjusted": s_raw,
        "adjusted": s_adj,
        "bootstrap_95": {"margin_vs_elo": gap_elo, "total_vs_level": gap_level,
                         "total_vs_unadjusted": gap_raw},
        "features_hash": feat_meta["features_hash"],
    }  # fmt: skip
    MARKER_PATH.write_text(json.dumps(result, indent=2) + "\n")
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name=f"phase19: postseason score test {TEST_SEASON}"):
            mlflow.set_tags({"kind": "test", "phase": "19"})
            mlflow.log_metrics({f"posttest_{k}": v for k, v in s_adj.items()})
            mlflow.log_artifact(str(MARKER_PATH))
    return result

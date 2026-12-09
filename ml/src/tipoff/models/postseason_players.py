"""Phase 19: the player projections on past postseasons (play-in and playoffs).

The player champion (``models/players.py``) trains on regular-season appearances. Before the site
shows projections for postseason games, this checks them on the 2016-17..2024-25 postseasons,
walk-forward: for season S, the champion recipe fit on every regular-season player-game through S
(its range correction learned on S's regular season by the fit through the season before, as the
champion's is), then S's play-in and playoff appearances projected. Postseason rows are built by
the same feature code with postseason appearances added to every player's series
(``build_player_features(season_types=...)``), so a playoff row's last-10 includes the earlier
playoff games. The saved player table is unchanged.

Rules, fixed before looking at any postseason number:

- **Minutes correction** (rotations tighten in the playoffs): the residual (real minus projected
  minutes) fit as ``a + b * projected`` on earlier postseasons, applied to minutes and, in
  proportion, to the stats and their ranges. Adopted if it lowers the pooled MAE of every target
  over the walk-forward seasons (the third postseason on).
- **Postseason ranges:** each stat's range widened (or narrowed) by a conformal correction from
  earlier postseasons. Adopted per stat if its coverage lands closer to 80%.
- **Shown at all:** only if, with the adopted adjustments, the model beats the last-10 baseline
  on the MAE of every target, pooled over the walk-forward seasons. Otherwise postseason
  projections stay off.

``validate`` writes ``ml/config/postseason_players.json`` and
``ml/reports/postseason_players_validation.md``. The 2025-26 postseason isn't touched here.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

import mlflow
import numpy as np
import pandas as pd

from tipoff.config import CONFIG_DIR, REPORTS_DIR, STAGED_DIR
from tipoff.features.players import BASELINE, TARGETS
from tipoff.models.players import (
    COVERAGE,
    STATS,
    PlayerModel,
    load_config,
    load_player_features,
    player_split,
)
from tipoff.models.postseason import MIN_PRIOR_SEASONS, VALID_SEASONS
from tipoff.models.train_baselines import setup_mlflow
from tipoff.models.train_game import _prev
from tipoff.models.train_player import EXPERIMENT, _fit_through
from tipoff.seasons import POSTSEASON_TYPES

CONFIG_PATH = CONFIG_DIR / "postseason_players.json"
REPORT_PATH = REPORTS_DIR / "postseason_players_validation.md"
POST_PREFIXES = ("004", "005")
MAX_RATIO = 1.5  # a minutes correction never scales a projection by more than this


def postseason_rows(staged_dir=STAGED_DIR) -> pd.DataFrame:
    """In-scope play-in and playoff appearances, with features over a series that includes
    earlier postseason games."""
    from tipoff.features.build import build_tables
    from tipoff.features.elo import EloParams
    from tipoff.features.players import build_player_features
    from tipoff.ingest.injury_report import load_staged

    staged = {n: pd.read_parquet(staged_dir / f"{n}.parquet")
              for n in ("games", "team_games", "player_games")}  # fmt: skip
    tables = build_tables(staged["games"], staged["team_games"], staged["player_games"],
                          elo_params=EloParams.load(),
                          injuries=load_staged(staged_dir, "am"))  # fmt: skip
    df = build_player_features(tables, staged["team_games"], staged["player_games"],
                               season_types=("regular", *POSTSEASON_TYPES))  # fmt: skip
    post = df[df["game_id"].str[:3].isin(POST_PREFIXES) & df["played"] & df["in_scope"]].copy()
    post["season_progress"] = post["season_progress"].clip(upper=1.0)
    post["season_type"] = np.where(post["game_id"].str[:3] == "005", "playin", "playoffs")
    return post


@dataclass
class PostseasonPlayerAdjust:
    """Minutes correction ``a + b * projected`` (0, 0 = none) and extra range per stat."""

    minutes_a: float = 0.0
    minutes_b: float = 0.0
    widen: dict[str, float] = field(default_factory=dict)

    def apply(self, pred: pd.DataFrame) -> pd.DataFrame:
        out = pred.copy()
        mins = out["minutes"].to_numpy(float)
        adj = np.clip(mins + self.minutes_a + self.minutes_b * mins, 0, 48)
        ratio = np.clip(np.divide(adj, mins, out=np.ones_like(mins), where=mins > 0),
                        0, MAX_RATIO)  # fmt: skip
        out["minutes"] = adj
        for stat in STATS:
            point = out[stat].to_numpy(float) * ratio
            w = self.widen.get(stat, 0.0)
            lo = np.clip(out[f"{stat}_lo"].to_numpy(float) * ratio - w, 0, None)
            hi = out[f"{stat}_hi"].to_numpy(float) * ratio + w
            out[stat] = point
            out[f"{stat}_lo"] = np.minimum(lo, point)
            out[f"{stat}_hi"] = np.maximum(hi, point)
        return out


def season_models(regular: pd.DataFrame, cfg: dict[str, Any], seasons) -> dict[str, PlayerModel]:
    """The champion recipe fit through each season, its range correction learned on that
    season's regular season by the fit through the season before."""
    models: dict[str, PlayerModel] = {}
    before = _fit_through(regular, _prev(seasons[0]), cfg)
    for s in seasons:
        cal = player_split(regular, "calibration", (s,))
        widen = before.calibrate(cal.X, cal.y)
        model = _fit_through(regular, s, cfg)
        model.widen = widen
        models[s] = before = model
    return models


def walk_forward(preds: pd.DataFrame, minutes: bool, ranges: tuple[str, ...]) -> pd.DataFrame:
    out = []
    for s in VALID_SEASONS:
        now = preds[preds["season"] == s]
        prior = preds[preds["season"] < s]
        if prior["season"].nunique() >= MIN_PRIOR_SEASONS:
            now = estimate(prior, minutes, ranges).apply(now)
        out.append(now)
    return pd.concat(out)


def estimate(prior: pd.DataFrame, minutes: bool, ranges: tuple[str, ...]) -> PostseasonPlayerAdjust:
    a = b = 0.0
    if minutes:
        x = prior["minutes"].to_numpy(float)
        b, a = np.polyfit(x, prior["y_minutes"].to_numpy(float) - x, 1)
    adj = PostseasonPlayerAdjust(float(a), float(b))
    moved = adj.apply(prior)
    for stat in ranges:
        y = moved[f"y_{stat}"].to_numpy(float)
        scores = np.maximum(moved[f"{stat}_lo"].to_numpy() - y, y - moved[f"{stat}_hi"].to_numpy())
        q = min(1.0, np.ceil((len(scores) + 1) * COVERAGE) / len(scores))
        adj.widen[stat] = float(np.quantile(scores, q, method="higher"))
    return adj


def summary(p: pd.DataFrame) -> dict[str, float]:
    m: dict[str, float] = {"rows": float(len(p))}
    for t in TARGETS:
        y = p[f"y_{t}"].to_numpy(float)
        m[f"{t}_mae"] = float(np.mean(np.abs(p[t].to_numpy() - y)))
        m[f"{t}_bias"] = float(np.mean(p[t].to_numpy() - y))
        m[f"{t}_baseline_mae"] = float(np.mean(np.abs(p[f"base_{t}"].to_numpy() - y)))
    for stat in STATS:
        y = p[f"y_{stat}"].to_numpy(float)
        m[f"{stat}_coverage"] = float(np.mean((y >= p[f"{stat}_lo"]) & (y <= p[f"{stat}_hi"])))
    return m


def _md(name: str, s: dict[str, float]) -> str:
    cells = " | ".join(f"{s[f'{t}_mae']:.2f} ({s[f'{t}_bias']:+.2f})" for t in TARGETS)
    cov = " | ".join(f"{s[f'{st}_coverage']:.1%}" for st in STATS)
    return f"| {name} | {cells} | {cov} |"


HEADER = ("| Projection | Minutes MAE (bias) | Points | Rebounds | Assists | Points in 80% "
          "| Rebounds in 80% | Assists in 80% |\n|---|---|---|---|---|---|---|---|")  # fmt: skip


def validate(log_to_mlflow: bool = True) -> dict[str, Any]:
    cfg = load_config()
    regular, feat_meta = load_player_features()
    post = postseason_rows()
    post = post[post["season"].isin(VALID_SEASONS)]
    models = season_models(regular, cfg, VALID_SEASONS)
    frames = []
    for s in VALID_SEASONS:
        rows = post[post["season"] == s]
        pred = models[s].predict(rows).assign(season=s, season_type=rows["season_type"],
                                              game_id=rows["game_id"])  # fmt: skip
        for t in TARGETS:
            pred[f"y_{t}"] = rows[t].to_numpy(float)
            pred[f"base_{t}"] = rows[BASELINE[t]].to_numpy(float)
        frames.append(pred)
    preds = pd.concat(frames)
    applies = lambda p: p[p["season"] >= VALID_SEASONS[MIN_PRIOR_SEASONS]]  # noqa: E731

    plain = applies(preds)
    corrected = applies(walk_forward(preds, minutes=True, ranges=()))
    s_plain, s_corr = summary(plain), summary(corrected)
    adopt_minutes = all(s_corr[f"{t}_mae"] < s_plain[f"{t}_mae"] for t in TARGETS)
    base = s_corr if adopt_minutes else s_plain
    widened = applies(walk_forward(preds, minutes=adopt_minutes, ranges=STATS))
    s_wide = summary(widened)
    ranges = tuple(st for st in STATS if abs(s_wide[f"{st}_coverage"] - COVERAGE)
                   < abs(base[f"{st}_coverage"] - COVERAGE))  # fmt: skip
    chosen = applies(walk_forward(preds, minutes=adopt_minutes, ranges=ranges))
    s_chosen = summary(chosen)
    show = all(s_chosen[f"{t}_mae"] < s_chosen[f"{t}_baseline_mae"] for t in TARGETS)
    final = estimate(preds, adopt_minutes, ranges)

    seasons = f"{VALID_SEASONS[MIN_PRIOR_SEASONS]}..{VALID_SEASONS[-1]}"
    choice = {
        **asdict(final),
        "minutes_adopted": adopt_minutes,
        "postseason_ranges": list(ranges),
        "show": show,
        "selected_on": f"walk-forward {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons",
        "rows": len(preds),
        "checks": {"seasons": seasons, "plain": s_plain, "minutes": s_corr,
                   "postseason_ranges": s_wide, "chosen": s_chosen},
        "features_hash": feat_meta["features_hash"],
    }  # fmt: skip
    CONFIG_PATH.write_text(json.dumps(choice, indent=2) + "\n")

    base_row = "| Last 10 games | " + " | ".join(
        f"{s_chosen[f'{t}_baseline_mae']:.2f}" for t in TARGETS) + " | | | |"  # fmt: skip
    per = "\n".join(_md(s, summary(preds[preds["season"] == s])) for s in VALID_SEASONS)
    by_role = "\n".join(
        _md(name, summary(plain[mask]))
        for name, mask in (("Starters (last 10)", plain["base_minutes"] >= 28),
                           ("Bench (last 10)", plain["base_minutes"] < 28))
    )  # fmt: skip
    REPORT_PATH.write_text(
        f"# Player projections on the postseason (Phase 19)\n\n"
        f"The player champion's recipe fit on every regular-season player-game through each "
        f"season, then that season's in-scope play-in and playoff appearances projected: "
        f"{len(preds):,} rows, {VALID_SEASONS[0]}..{VALID_SEASONS[-1]}. MAE, with the mean "
        f"error (projected minus real) in brackets.\n\n"
        f"## By postseason, as is\n\n{HEADER}\n{per}\n\n"
        f"## Starters and bench, walk-forward seasons, as is\n\n{HEADER}\n{by_role}\n\n"
        f"## The adjustments, walk-forward on {seasons}\n\n{HEADER}\n"
        f"{_md('Champion as is', s_plain)}\n{_md('+ minutes correction', s_corr)}\n"
        f"{_md('+ postseason ranges', s_wide)}\n{_md('**Chosen**', s_chosen)}\n{base_row}\n\n"
        f"Rules, fixed beforehand: the minutes correction if it lowers every target's MAE "
        f"(**{'adopted' if adopt_minutes else 'not adopted'}**); postseason ranges per stat if "
        f"coverage lands closer to 80% (**{', '.join(ranges) or 'none'}**); shown on the site "
        f"only if every target beats the last-10 baseline (**{'yes' if show else 'no'}**).\n\n"
        f"Final adjustment, from all nine postseasons: minutes {final.minutes_a:+.2f} "
        f"{final.minutes_b:+.3f} x projected; extra range "
        f"{', '.join(f'{k} {v:+.2f}' for k, v in final.widen.items()) or 'none'}.\n"
    )
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name="phase19: postseason player walk-forward"):
            mlflow.set_tags({"kind": "backtest", "phase": "19"})
            mlflow.log_params({"minutes_adopted": adopt_minutes, "ranges": ",".join(ranges),
                               "show": show,
                               "features_hash": feat_meta["features_hash"]})  # fmt: skip
            for name, s in (("plain", s_plain), ("chosen", s_chosen)):
                mlflow.log_metrics({f"post_{name}_{k}": v for k, v in s.items()})
            mlflow.log_artifact(str(REPORT_PATH))
            mlflow.log_artifact(str(CONFIG_PATH))
    return {"choice": choice, "plain": s_plain, "minutes": s_corr, "widened": s_wide,
            "chosen": s_chosen}  # fmt: skip


def load_adjustment() -> PostseasonPlayerAdjust:
    if not CONFIG_PATH.exists():
        raise FileNotFoundError("Run `tipoff evaluate --postseason --player` first.")
    c = json.loads(CONFIG_PATH.read_text())
    return PostseasonPlayerAdjust(c["minutes_a"], c["minutes_b"], dict(c["widen"]))

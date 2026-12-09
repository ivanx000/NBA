"""Phase 19: the win model on the postseason (play-in and playoffs).

The user's decision (2026-12-08): the regular-season model predicts the postseason as is, with an
adjustment only where past postseasons show a clear miss. Nothing here trains on postseason games
except that one candidate adjustment.

- ``validate``: walk-forward over the 2016-17..2024-25 postseasons. For season S the champion's
  recipe is fit on every regular-season game through S (all played before S's postseason), its
  calibrator fit out of time on S's regular season (as ``train_champion`` does with the latest
  season), and S's play-in and playoff games are predicted. Baselines: the home team at the
  training home-win rate, and Elo (a logistic on the Elo difference, same training rows).
  The one candidate adjustment, **postseason Platt**, refits ``a · logit(p) + b`` on the earlier
  postseasons' walk-forward predictions (from the third season on). It is adopted only if it beats
  the plain model's pooled log loss by at least ``ADOPT_MARGIN`` on the seasons where it applies
  (a rule fixed before looking). The choice goes to ``ml/config/postseason.json``.
- ``final_test``: the one-time test on the 2025-26 postseason, with the chosen adjustment. A
  marker file makes later runs refuse unless forced (new major versions only).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import mlflow
import numpy as np
import pandas as pd
from scipy.special import logit

from tipoff.config import CONFIG_DIR, FIGURES_DIR, FIRST_SEASON, REPORTS_DIR, TEST_SEASON
from tipoff.evaluate.metrics import compute_metrics, metrics_table, reliability_plot, to_markdown
from tipoff.features.columns import FEATURE_COLUMNS, TARGET
from tipoff.models import baselines
from tipoff.models.data import load_features, make_split, seasons_through
from tipoff.models.final import LABELS, TestAlreadyRunError, load_config, template
from tipoff.models.game_outcome import Calibrator, GameModel
from tipoff.models.train_baselines import setup_mlflow
from tipoff.models.train_game import out_of_time_calibrator
from tipoff.seasons import POSTSEASON_TYPES, season_from_start_year, season_start_year

POSTSEASON_CONFIG_PATH = CONFIG_DIR / "postseason.json"
VALID_SEASONS = tuple(season_from_start_year(y) for y in range(2016, 2025))  # 2016-17..2024-25
MIN_PRIOR_SEASONS = 2  # postseason Platt needs at least this many earlier postseasons
ADOPT_MARGIN = 0.002  # log loss the adjustment must save, pooled, to be adopted
MARKER_PATH = REPORTS_DIR / f"test_postseason_{TEST_SEASON}.json"


def _split_types(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    in_window = df["season"].map(season_start_year) >= season_start_year(FIRST_SEASON)
    df = df[df["played"] & in_window]
    return df[df["season_type"] == "regular"], df[df["season_type"].isin(POSTSEASON_TYPES)]


def fit_for_season(cfg: dict[str, Any], regular: pd.DataFrame, season: str) -> GameModel:
    """The champion recipe as it would stand at the end of ``season``'s regular season."""
    fit = make_split(regular, "fit", seasons_through(season, FIRST_SEASON))
    model = template(cfg).fit(fit.X, fit.y)
    method = cfg["candidates"][cfg["kind"]]["calibration"]
    model.calibrator = out_of_time_calibrator(template(cfg), regular, season, method)
    return model


def season_predictions(cfg: dict[str, Any], regular: pd.DataFrame, post: pd.DataFrame,
                       season: str) -> pd.DataFrame:  # fmt: skip
    """Walk-forward predictions for ``season``'s play-in and playoff games."""
    now = post[post["season"] == season]
    fit = make_split(regular, "fit", seasons_through(season, FIRST_SEASON))
    model = fit_for_season(cfg, regular, season)
    elo = baselines.elo_logistic().fit(fit.X, fit.y)
    return pd.DataFrame({
        "game_id": now["game_id"].to_numpy(),
        "season": season,
        "season_type": now["season_type"].to_numpy(),
        "game_date": now["game_date"].to_numpy(),
        "home_win": now[TARGET].astype(int).to_numpy(),
        "p_model": model.predict_proba(now[FEATURE_COLUMNS]),
        "p_elo": elo.predict_proba(now[FEATURE_COLUMNS])[:, 1],
        "p_home": float(fit.y.mean()),
    })  # fmt: skip


def postseason_platt(prior: pd.DataFrame) -> Calibrator | None:
    """``a · logit(p) + b`` fit on earlier postseasons' predictions (None if too few seasons)."""
    if prior["season"].nunique() < MIN_PRIOR_SEASONS:
        return None
    raw = logit(np.clip(prior["p_model"].to_numpy(), 1e-6, 1 - 1e-6))
    return Calibrator.fit("platt", raw, prior["home_win"].to_numpy())


def apply(cal: Calibrator | None, p: np.ndarray) -> np.ndarray:
    if cal is None:
        return p
    return cal(logit(np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)))


def _table(preds: pd.DataFrame, cols: dict[str, str]) -> pd.DataFrame:
    return metrics_table({k: compute_metrics(preds["home_win"], preds[c]) for k, c in cols.items()})


def _calibration(preds: pd.DataFrame, col: str) -> pd.DataFrame:
    """Favorite's side: the model's chance for its pick against how often the pick won."""
    fav = np.maximum(preds[col], 1 - preds[col])
    won = np.where(preds[col] >= 0.5, preds["home_win"], 1 - preds["home_win"])
    bins = pd.cut(fav, [0.5, 0.6, 0.7, 0.8, 1.0], include_lowest=True)
    return (pd.DataFrame({"bin": bins, "said": fav, "won": won})
            .groupby("bin", observed=True).agg(games=("won", "size"), said=("said", "mean"),
                                               won=("won", "mean")))  # fmt: skip


def validate(log_to_mlflow: bool = True) -> dict[str, Any]:
    cfg = load_config()
    df, feat_meta = load_features(postseason=True)
    regular, post = _split_types(df)
    preds = pd.concat([season_predictions(cfg, regular, post, s) for s in VALID_SEASONS],
                      ignore_index=True)  # fmt: skip

    # The candidate: postseason Platt, walk-forward (each season adjusted by the earlier ones).
    adjusted = []
    for s in VALID_SEASONS:
        cal = postseason_platt(preds[preds["season"] < s])
        adjusted.append(apply(cal, preds.loc[preds["season"] == s, "p_model"].to_numpy()))
    preds["p_platt"] = np.concatenate(adjusted)
    applies = preds["season"] >= VALID_SEASONS[MIN_PRIOR_SEASONS]

    champion = LABELS[cfg["kind"]]
    cols = {"Home team": "p_home", "Elo": "p_elo", champion: "p_model"}
    table = _table(preds, cols)
    by_type = {t: _table(preds[preds["season_type"] == t], cols) for t in POSTSEASON_TYPES}
    plain = compute_metrics(preds.loc[applies, "home_win"], preds.loc[applies, "p_model"])
    platt = compute_metrics(preds.loc[applies, "home_win"], preds.loc[applies, "p_platt"])
    adopt = plain["log_loss"] - platt["log_loss"] >= ADOPT_MARGIN
    by_season = preds.groupby("season").apply(
        lambda g: pd.Series({
            "games": len(g),
            "home_rate": g["home_win"].mean(),
            "elo": compute_metrics(g["home_win"], g["p_elo"])["log_loss"],
            "model": compute_metrics(g["home_win"], g["p_model"])["log_loss"],
            "platt": compute_metrics(g["home_win"], g["p_platt"])["log_loss"],
        }),
        include_groups=False,
    )  # fmt: skip
    beats_elo = int((by_season["model"] < by_season["elo"]).sum())
    cal_table = _calibration(preds, "p_model")

    final_cal = postseason_platt(preds) if adopt else None
    choice = {
        "adjustment": "platt" if adopt else "none",
        "platt": None if final_cal is None else {"a": final_cal.a, "b": final_cal.b},
        "selected_on": f"walk-forward {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons",
        "n_games": len(preds),
        "log_loss": {k.lower().replace(" ", "_"): float(r.log_loss) for k, r in table.iterrows()},
        "platt_check": {"plain": plain["log_loss"], "platt": platt["log_loss"],
                        "seasons": f"{VALID_SEASONS[MIN_PRIOR_SEASONS]}..{VALID_SEASONS[-1]}"},
        "features_hash": feat_meta["features_hash"],
    }  # fmt: skip
    POSTSEASON_CONFIG_PATH.write_text(json.dumps(choice, indent=2) + "\n")

    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    fig = FIGURES_DIR / "calibration_postseason.png"
    reliability_plot(
        preds["home_win"],
        {"Elo": preds["p_elo"], champion: preds["p_model"]},
        fig,
        f"{champion} vs Elo: postseasons {VALID_SEASONS[0]}..{VALID_SEASONS[-1]}",
    )
    season_md = "\n".join(
        f"| {s} | {int(r.games)} | {r.home_rate:.1%} | {r.elo:.4f} | {r.model:.4f} "
        f"| {r.platt:.4f} |"
        for s, r in by_season.iterrows()
    )
    cal_md = "\n".join(f"| {b} | {int(r.games)} | {r.said:.1%} | {r.won:.1%} |"
                       for b, r in cal_table.iterrows())  # fmt: skip
    type_md = "\n\n".join(f"### {t}\n\n{to_markdown(tb)}" for t, tb in by_type.items())
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "postseason_validation.md").write_text(
        f"# Postseason validation (Phase 19)\n\n"
        f"Walk-forward over the {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons: for each, the "
        f"champion recipe (**{champion}**) fit on every regular-season game through that season, "
        f"its calibrator out of time on that regular season, then every play-in and playoff game "
        f"predicted ({len(preds):,} games; home teams won {preds['home_win'].mean():.1%}). "
        f"The {TEST_SEASON} postseason is left for the one-time test.\n\n"
        f"{to_markdown(table)}\n\nBetter than Elo in {beats_elo} of {len(by_season)} "
        f"postseasons.\n\n{type_md}\n\n## By postseason (log loss)\n\n"
        f"| Season | Games | Home won | Elo | {champion} | + postseason Platt |\n"
        f"|---|---|---|---|---|---|\n{season_md}\n\n"
        f"## Calibration ({champion}, favorite's side)\n\n| Model said | Games | Said | Won |\n"
        f"|---|---|---|---|\n{cal_md}\n\n"
        f"## The one candidate adjustment\n\nPostseason Platt (refit on the earlier postseasons' "
        f"predictions), on {choice['platt_check']['seasons']}: log loss {platt['log_loss']:.4f} "
        f"against {plain['log_loss']:.4f} without it. Rule, fixed beforehand: adopt only if it "
        f"saves at least {ADOPT_MARGIN}. **{'Adopted' if adopt else 'Not adopted'}.**\n"
    )
    if log_to_mlflow:
        setup_mlflow()
        with mlflow.start_run(run_name="phase19: postseason walk-forward"):
            mlflow.set_tags({"kind": "backtest", "phase": "19", "champion_kind": cfg["kind"]})
            mlflow.log_params({"seasons": f"{VALID_SEASONS[0]}..{VALID_SEASONS[-1]}",
                               "n_games": len(preds), "adjustment": choice["adjustment"],
                               "features_hash": feat_meta["features_hash"]})  # fmt: skip
            for name, row in table.iterrows():
                key = name.lower().replace(" ", "_")
                mlflow.log_metrics({f"post_{key}_{m}": float(v) for m, v in row.items()})
            mlflow.log_metrics({"post_platt_check_plain": plain["log_loss"],
                                "post_platt_check_platt": platt["log_loss"]})  # fmt: skip
            mlflow.log_artifact(str(REPORTS_DIR / "postseason_validation.md"))
            mlflow.log_artifact(str(POSTSEASON_CONFIG_PATH))
            mlflow.log_artifact(str(fig))
    return {"table": table, "by_season": by_season, "calibration": cal_table, "choice": choice,
            "predictions": preds}  # fmt: skip


def load_postseason_config() -> dict[str, Any]:
    if not POSTSEASON_CONFIG_PATH.exists():
        raise FileNotFoundError("Run `tipoff evaluate --postseason` first.")
    return json.loads(POSTSEASON_CONFIG_PATH.read_text())


def adjustment(cfg: dict[str, Any] | None = None) -> Calibrator | None:
    """The adopted postseason adjustment (None: the model's probabilities as they are)."""
    cfg = cfg or load_postseason_config()
    if cfg["adjustment"] != "platt":
        return None
    return Calibrator("platt", cfg["platt"]["a"], cfg["platt"]["b"])


def final_test(force: bool = False, log_to_mlflow: bool = True) -> dict[str, Any]:
    """The one-time test on the 2025-26 postseason, with the adjustment chosen in ``validate``."""
    if MARKER_PATH.exists() and not force:
        raise TestAlreadyRunError(
            f"The {TEST_SEASON} postseason test already ran ({MARKER_PATH.name}). Re-running it "
            "turns it into a tuning set. Pass --force-retest only for a new major version."
        )
    choice = load_postseason_config()
    cfg = load_config()
    df, feat_meta = load_features(postseason=True)
    regular, post = _split_types(df)
    preds = season_predictions(cfg, regular, post, TEST_SEASON)
    preds["p_final"] = apply(adjustment(choice), preds["p_model"].to_numpy())
    champion = LABELS[cfg["kind"]]
    label = champion if choice["adjustment"] == "none" else f"{champion} + postseason Platt"
    table = _table(preds, {"Home team": "p_home", "Elo": "p_elo", label: "p_final"})
    if choice["adjustment"] != "none":
        table = pd.concat([table, _table(preds, {f"{champion} (no adjustment)": "p_model"})])

    (REPORTS_DIR / f"test_postseason_{TEST_SEASON}.md").write_text(
        f"# Postseason test: {TEST_SEASON}\n\n"
        f"Run once. The champion recipe fit on every regular-season game through {TEST_SEASON}, "
        f"its calibrator out of time on the {TEST_SEASON} regular season, the adjustment chosen on "
        f"the {VALID_SEASONS[0]}..{VALID_SEASONS[-1]} postseasons "
        f"(**{choice['adjustment']}**), then every {TEST_SEASON} play-in and playoff game "
        f"({len(preds)}; home teams won {preds['home_win'].mean():.1%}).\n\n{to_markdown(table)}\n"
    )
    result = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "test_season": TEST_SEASON,
        "n_games": len(preds),
        "adjustment": choice["adjustment"],
        "features_hash": feat_meta["features_hash"],
        "metrics": table.to_dict(orient="index"),
    }
    MARKER_PATH.write_text(json.dumps(result, indent=2) + "\n")
    if log_to_mlflow:
        setup_mlflow()
        with mlflow.start_run(run_name=f"phase19: postseason test {TEST_SEASON}"):
            mlflow.set_tags({"kind": "test", "phase": "19", "champion_kind": cfg["kind"]})
            mlflow.log_params({"test_season": TEST_SEASON, "n_test": len(preds),
                               "adjustment": choice["adjustment"]})  # fmt: skip
            for name, row in table.iterrows():
                key = name.lower().replace(" ", "_").replace("(", "").replace(")", "")
                mlflow.log_metrics({f"posttest_{key}_{m}": float(v) for m, v in row.items()})
            mlflow.log_artifact(str(MARKER_PATH))
    return {"table": table, "result": result}

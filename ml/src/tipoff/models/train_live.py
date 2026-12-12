"""Pick, test and register the live win-probability model (Phase 20).

- ``select``: fit each candidate on 2019-20..2023-24, score it on the 2024-25 minute grid next to
  the two baselines (the pregame chance alone; margin and time with no pregame input), write
  ``ml/config/live_model.json`` and ``ml/reports/live_selection_validation.md``, log to MLflow.
- ``final_test``: the one-time 2025-26 test (fit on 2019-20..2024-25). Never picks anything.
- ``train_live_champion``: fit on 2019-20..2025-26 and register ``tipoff-live@champion``.

Training rows are every regular-season and postseason play of the training seasons, each game
weighing the same.
"""

from __future__ import annotations

import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import mlflow
import mlflow.pyfunc
import numpy as np
import pandas as pd

from tipoff.config import ML_DIR, REPORTS_DIR, STAGED_DIR
from tipoff.ingest.pbp import load_pbp
from tipoff.models.final import TestAlreadyRunError
from tipoff.models.live import (
    LIVE_TEST_SEASON,
    LIVE_TRAIN_SEASONS,
    LIVE_VALID_SEASON,
    LiveModel,
    brier,
    by_minute,
    calibration,
    load_priors,
    log_loss,
    minute_grid,
    training_rows,
)
from tipoff.models.train_baselines import setup_mlflow

EXPERIMENT = "tipoff-live"
REGISTERED_MODEL = "tipoff-live"
LIVE_MODEL_CONFIG_PATH = ML_DIR / "config" / "live_model.json"
MARKER_PATH = REPORTS_DIR / f"test_live_{LIVE_TEST_SEASON}.json"
CANDIDATES: dict[str, dict] = {
    "logistic": {"kind": "logistic", "params": {"C": 10.0}},
    "lgbm-15": {"kind": "lgbm", "params": {"num_leaves": 15}},
    "lgbm-63": {"kind": "lgbm", "params": {"num_leaves": 63}},
}
BASELINES = {"prior": "Pregame chance alone", "no_prior": "Margin and time (no pregame input)"}
LABELS = {"logistic": "Logistic, time-scaled", "lgbm-15": "LightGBM (15 leaves)",
          "lgbm-63": "LightGBM (63 leaves)", **BASELINES}  # fmt: skip


def season_rows(seasons: list[str] | tuple[str, ...]) -> pd.DataFrame:
    seasons = list(seasons)
    games = pd.read_parquet(STAGED_DIR / "games.parquet")
    return training_rows(load_pbp(seasons), load_priors(seasons), games)


def _score(grid: pd.DataFrame, models: dict[str, LiveModel]) -> dict[str, Any]:
    y = grid["home_win"].to_numpy()
    preds = {k: m.predict(grid) for k, m in models.items()}
    overall = {k: {"log_loss": round(log_loss(y, p), 5), "brier": round(brier(y, p), 5)}
               for k, p in preds.items()}  # fmt: skip
    post = (grid["season_type"] != "regular").to_numpy()
    split = {}
    if post.any():
        split = {k: {"regular": round(log_loss(y[~post], p[~post]), 5),
                     "postseason": round(log_loss(y[post], p[post]), 5)}
                 for k, p in preds.items()}  # fmt: skip
    return {"overall": overall, "split": split, "preds": preds,
            "n_games": int(grid["game_id"].nunique()), "n_states": len(grid)}  # fmt: skip


def _minute_table(grid: pd.DataFrame, preds: dict[str, np.ndarray], keys: list[str]) -> str:
    table = by_minute(grid, {k: preds[k] for k in keys})
    head = "| Minutes | States | " + " | ".join(LABELS[k] for k in keys) + " |"
    sep = "|---|---:|" + "---:|" * len(keys)
    body = "\n".join(
        f"| {r['minutes']} | {r['states']:,} | " + " | ".join(f"{r[k]:.4f}" for k in keys) + " |"
        for _, r in table.iterrows()
    )
    return f"{head}\n{sep}\n{body}"


def _calibration_table(y: np.ndarray, p: np.ndarray) -> str:
    cal = calibration(y, p)
    rows = "\n".join(f"| {r.predicted:.3f} | {r.actual:.3f} | {r.n:,} |" for r in cal.itertuples())
    return f"| Predicted | Actual | States |\n|---:|---:|---:|\n{rows}"


def select(log_to_mlflow: bool = True) -> dict[str, Any]:
    train = season_rows(LIVE_TRAIN_SEASONS)
    valid = minute_grid(season_rows([LIVE_VALID_SEASON]))
    models = {k: LiveModel(k).fit(train) for k in BASELINES}
    for name, c in CANDIDATES.items():
        models[name] = LiveModel(c["kind"], dict(c["params"])).fit(train)
    res = _score(valid, models)
    champion = min(CANDIDATES, key=lambda k: res["overall"][k]["log_loss"])
    cfg = {
        "champion": champion, **CANDIDATES[champion],
        "selected_on": LIVE_VALID_SEASON, "trained_on": list(LIVE_TRAIN_SEASONS),
        "valid": res["overall"], "valid_split": res["split"],
        "n_train_games": int(train["game_id"].nunique()), "n_valid_games": res["n_games"],
    }  # fmt: skip
    LIVE_MODEL_CONFIG_PATH.write_text(json.dumps(cfg, indent=2) + "\n")

    keys = ["prior", "no_prior", *CANDIDATES]
    y = valid["home_win"].to_numpy()
    lines = [f"| {'**' if k == champion else ''}{LABELS[k]}{'**' if k == champion else ''} | "
             f"{res['overall'][k]['log_loss']:.4f} | {res['overall'][k]['brier']:.4f} |"
             + (f" {res['split'][k]['regular']:.4f} | {res['split'][k]['postseason']:.4f} |"
                if res["split"] else "") for k in keys]  # fmt: skip
    report = REPORTS_DIR / "live_selection_validation.md"
    report.write_text(
        f"# Live win probability: model selection on {LIVE_VALID_SEASON}\n\n"
        f"Fit on {LIVE_TRAIN_SEASONS[0]}..{LIVE_TRAIN_SEASONS[-1]} "
        f"({cfg['n_train_games']:,} games, every play, each game weighing the same); scored on "
        f"each {LIVE_VALID_SEASON} game's state at every minute of play ({res['n_games']:,} games, "
        f"{res['n_states']:,} states; the final buzzer isn't graded). The pregame chance is out "
        f"of time for every game.\n\n"
        f"| Model | Log loss | Brier |"
        + (" Regular | Postseason |" if res["split"] else "")
        + "\n|---|---:|---:|"
        + ("---:|---:|" if res["split"] else "")
        + "\n"
        + "\n".join(lines)
        + "\n\n"
        "## By minute of the game (log loss)\n\n"
        + _minute_table(valid, res["preds"], keys)
        + "\n\n"
        f"## Calibration: {LABELS[champion]}\n\n"
        + _calibration_table(y, res["preds"][champion])
        + "\n"
    )
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name="phase20: live model selection"):
            mlflow.set_tags({"kind": "selection", "phase": "20", "champion": champion})
            mlflow.log_params({"train": f"{LIVE_TRAIN_SEASONS[0]}..{LIVE_TRAIN_SEASONS[-1]}",
                               "valid": LIVE_VALID_SEASON, "n_train_games": cfg["n_train_games"],
                               "n_valid_games": res["n_games"]})  # fmt: skip
            for k, m in res["overall"].items():
                mlflow.log_metrics({f"{k}_log_loss": m["log_loss"], f"{k}_brier": m["brier"]})
            mlflow.log_artifact(str(LIVE_MODEL_CONFIG_PATH))
            mlflow.log_artifact(str(report))
    return {**cfg, "report": str(report)}


def load_live_config() -> dict[str, Any]:
    if not LIVE_MODEL_CONFIG_PATH.exists():
        raise FileNotFoundError("Run `tipoff train --only live` first.")
    return json.loads(LIVE_MODEL_CONFIG_PATH.read_text())


def _from_config(cfg: dict[str, Any]) -> LiveModel:
    return LiveModel(cfg["kind"], dict(cfg["params"]))


def final_test(force: bool = False, log_to_mlflow: bool = True) -> dict[str, Any]:
    """The one-time 2025-26 test: the chosen recipe fit on 2019-20..2024-25."""
    if MARKER_PATH.exists() and not force:
        raise TestAlreadyRunError(
            f"The {LIVE_TEST_SEASON} live test already ran ({MARKER_PATH.name}). "
            "Pass --force-retest only for a new major version."
        )
    cfg = load_live_config()
    train = season_rows([*LIVE_TRAIN_SEASONS, LIVE_VALID_SEASON])
    test = minute_grid(season_rows([LIVE_TEST_SEASON]))
    models = {k: LiveModel(k).fit(train) for k in BASELINES}
    models["champion"] = _from_config(cfg).fit(train)
    res = _score(test, models)
    keys = ["prior", "no_prior", "champion"]
    LABELS["champion"] = f"**{LABELS[cfg['champion']]}**"
    y = test["home_win"].to_numpy()
    (REPORTS_DIR / f"test_live_{LIVE_TEST_SEASON}.md").write_text(
        f"# Live win probability: test on {LIVE_TEST_SEASON}\n\n"
        f"Run once, after selection ({LABELS[cfg['champion']]}, picked on {LIVE_VALID_SEASON}). "
        f"Fit on {LIVE_TRAIN_SEASONS[0]}..{LIVE_VALID_SEASON}; scored on every {LIVE_TEST_SEASON} "
        f"game's state at each minute ({res['n_games']:,} games, {res['n_states']:,} states).\n\n"
        "| Model | Log loss | Brier | Regular | Postseason |\n|---|---:|---:|---:|---:|\n"
        + "\n".join(
            f"| {LABELS[k]} | {res['overall'][k]['log_loss']:.4f} | "
            f"{res['overall'][k]['brier']:.4f} | {res['split'][k]['regular']:.4f} | "
            f"{res['split'][k]['postseason']:.4f} |"
            for k in keys
        )
        + "\n\n## By minute of the game (log loss)\n\n"
        + _minute_table(test, res["preds"], keys)
        + "\n\n## Calibration\n\n"
        + _calibration_table(y, res["preds"]["champion"])
        + "\n"
    )
    result = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "test_season": LIVE_TEST_SEASON, "champion": cfg["champion"],
        "n_games": res["n_games"], "n_states": res["n_states"],
        "overall": res["overall"], "split": res["split"],
    }  # fmt: skip
    MARKER_PATH.write_text(json.dumps(result, indent=2) + "\n")
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name=f"phase20: live test {LIVE_TEST_SEASON}"):
            mlflow.set_tags({"kind": "test", "phase": "20", "champion": cfg["champion"]})
            for k, m in res["overall"].items():
                mlflow.log_metrics({f"test_{k}_log_loss": m["log_loss"],
                                    f"test_{k}_brier": m["brier"]})  # fmt: skip
            mlflow.log_artifact(str(MARKER_PATH))
    return result


class TipoffLiveModel(mlflow.pyfunc.PythonModel):
    """MLflow wrapper: ``predict`` returns the home win chance for game states."""

    def load_context(self, context) -> None:
        self.live_model: LiveModel = joblib.load(context.artifacts["live_model"])

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:
        return pd.DataFrame({"p_home_win": self.live_model.predict(model_input)})


def fit_through(seasons: list[str], version: str) -> LiveModel:
    """The configured recipe fit on ``seasons`` (used by the champion and the backfill)."""
    cfg = load_live_config()
    model = _from_config(cfg).fit(season_rows(seasons))
    model.version = version
    model.trained_at = datetime.now(UTC)
    model.train_window = f"{seasons[0]}..{seasons[-1]}"
    return model


def train_live_champion(version: str = "live-v1") -> dict[str, Any]:
    """Fit on 2019-20..2025-26 and register it as tipoff-live@champion."""
    seasons = [*LIVE_TRAIN_SEASONS, LIVE_VALID_SEASON, LIVE_TEST_SEASON]
    model = fit_through(seasons, version)
    setup_mlflow(EXPERIMENT)
    client = mlflow.MlflowClient()
    with mlflow.start_run(run_name=f"champion: {version} through {seasons[-1]}") as run:
        mlflow.set_tags({"kind": "champion", "phase": "20", "model_kind": model.kind})
        mlflow.log_params({"model_kind": model.kind, "train_window": model.train_window,
                           "version": version, **model.params})  # fmt: skip
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "live_model.joblib"
            joblib.dump(model, path)
            mlflow.pyfunc.log_model(name="model", python_model=TipoffLiveModel(),
                                    artifacts={"live_model": str(path)})  # fmt: skip
        mlflow.log_artifact(str(LIVE_MODEL_CONFIG_PATH))
    mv = mlflow.register_model(f"runs:/{run.info.run_id}/model", REGISTERED_MODEL)
    client.set_model_version_tag(REGISTERED_MODEL, mv.version, "live_version", version)
    client.set_registered_model_alias(REGISTERED_MODEL, "champion", mv.version)
    model.mlflow_run_id = run.info.run_id
    return {"version": mv.version, "run_id": run.info.run_id, "model": model,
            "train_window": model.train_window}  # fmt: skip


def load_live_champion() -> LiveModel:
    setup_mlflow(EXPERIMENT)
    pyfunc = mlflow.pyfunc.load_model(f"models:/{REGISTERED_MODEL}@champion")
    return pyfunc.unwrap_python_model().live_model

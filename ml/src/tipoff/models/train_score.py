"""Phase 18 model selection for the projected score (the test season is never used here).

For each target (the home margin, the total points):
1. Anchored: the penalty on the adjustments, chosen on rolling validation (strongest within
   RMSE_TOLERANCE of the best pooled RMSE).
2. Ridge: alpha chosen the same way.
3. LightGBM: tuned with Optuna on 2024-25 (trained 2015-16..2023-24), then rolled.
4. Champion = lowest pooled RMSE on rolling validation (2019-20..2024-25: each season predicted by
   a model trained only on the seasons before it). Its pooled out-of-time residual SD is ``sigma``.

Reported next to the baselines (even game, average home edge, Elo margin; the league's scoring
level, last season's mean), with the 80% range's coverage, the margin's implied win chance scored
by log loss, and how often the margin's favorite differs from the win model's.

Writes ml/config/score_model.json and ml/reports/score_selection_validation.md; logs to MLflow.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import mlflow
import mlflow.pyfunc
import numpy as np
import optuna
import pandas as pd
from scipy.stats import norm

from tipoff.config import CONFIG_DIR, FIRST_SEASON, REPORTS_DIR, TEST_SEASON, VALID_SEASON
from tipoff.evaluate.metrics import compute_metrics
from tipoff.models.baselines import SEED
from tipoff.models.data import load_features, make_split, seasons_through
from tipoff.models.score import (
    BASELINES,
    KINDS,
    TARGETS,
    Z80,
    ScoreModel,
    ScorePair,
    add_last_season_total,
    score_metrics,
)
from tipoff.models.train_baselines import setup_mlflow
from tipoff.models.train_game import _prev, rolling_seasons
from tipoff.seasons import season_start_year

SCORE_MODEL_CONFIG_PATH = CONFIG_DIR / "score_model.json"
EXPERIMENT = "tipoff-score"
ANCHOR_LAMBDAS = (30.0, 100.0, 300.0, 1000.0, 3000.0, 10000.0, 30000.0)
RIDGE_ALPHAS = (1.0, 10.0, 100.0, 1000.0, 10000.0)
RMSE_TOLERANCE = 0.005  # points: prefer the stronger penalty when this close to the best
LABELS = {
    "even": "Even game",
    "home": "Average home edge",
    "elo": "Elo margin",
    "level": "League scoring level",
    "last_season": "Last season's mean",
    "anchored": "Anchored",
    "ridge": "Ridge",
    "lgbm": "LightGBM",
}


def _rows(df: pd.DataFrame, seasons: tuple[str, ...]) -> pd.DataFrame:
    return make_split(df, "rows", seasons).meta


def rolling(df: pd.DataFrame, target: str, make) -> dict[str, Any]:
    """Each rolling season predicted by ``make()`` trained on every earlier season."""
    col = TARGETS[target]
    per, preds = {}, []
    for season in rolling_seasons():
        fit = _rows(df, seasons_through(_prev(season)))
        rows = _rows(df, (season,))
        pred = make().fit(fit, fit[col]).predict(rows)
        per[season] = score_metrics(rows[col], pred)
        preds.append(
            pd.DataFrame(
                {
                    "game_id": rows["game_id"].to_numpy(),
                    "season": season,
                    "y": rows[col].to_numpy(),
                    "pred": pred,
                }
            )
        )
    allp = pd.concat(preds, ignore_index=True)
    return {"per_season": per, "pooled": score_metrics(allp["y"], allp["pred"]), "preds": allp}


def _strongest(scores: dict[float, dict[str, Any]]) -> float:
    best = min(v["pooled"]["rmse"] for v in scores.values())
    return max(k for k, v in scores.items() if v["pooled"]["rmse"] <= best + RMSE_TOLERANCE)


def tune_lgbm(df: pd.DataFrame, target: str, n_trials: int) -> dict[str, Any]:
    optuna.logging.set_verbosity(optuna.logging.WARNING)
    col = TARGETS[target]
    train = _rows(df, seasons_through(_prev(VALID_SEASON)))
    valid = _rows(df, (VALID_SEASON,))

    def objective(trial: optuna.Trial) -> float:
        params = {
            "n_estimators": trial.suggest_int("n_estimators", 100, 1500, step=50),
            "learning_rate": trial.suggest_float("learning_rate", 0.005, 0.1, log=True),
            "num_leaves": trial.suggest_int("num_leaves", 4, 63),
            "min_child_samples": trial.suggest_int("min_child_samples", 20, 400, log=True),
            "subsample": trial.suggest_float("subsample", 0.5, 1.0),
            "subsample_freq": 1,
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.4, 1.0),
            "reg_alpha": trial.suggest_float("reg_alpha", 1e-3, 10.0, log=True),
            "reg_lambda": trial.suggest_float("reg_lambda", 1e-3, 30.0, log=True),
        }
        m = ScoreModel(target, "lgbm", lgbm_params=params).fit(train, train[col])
        return score_metrics(valid[col], m.predict(valid))["rmse"]

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=SEED))
    study.optimize(objective, n_trials=n_trials)
    return {**study.best_params, "subsample_freq": 1}


def select_target(df: pd.DataFrame, target: str, n_trials: int) -> dict[str, Any]:
    lam_scores = {
        lam: rolling(df, target, lambda lam=lam: ScoreModel(target, "anchored", lam=lam))
        for lam in ANCHOR_LAMBDAS
    }
    lam = _strongest(lam_scores)
    alpha_scores = {
        a: rolling(df, target, lambda a=a: ScoreModel(target, "ridge", alpha=a))
        for a in RIDGE_ALPHAS
    }
    alpha = _strongest(alpha_scores)
    params = tune_lgbm(df, target, n_trials)
    results = {
        **{b: rolling(df, target, lambda b=b: ScoreModel(target, b)) for b in BASELINES[target]},
        "anchored": lam_scores[lam],
        "ridge": alpha_scores[alpha],
        "lgbm": rolling(df, target, lambda: ScoreModel(target, "lgbm", lgbm_params=params)),
    }
    champion = min(KINDS, key=lambda k: results[k]["pooled"]["rmse"])
    sigma = results[champion]["pooled"]["rmse"]
    return {
        "results": results,
        "champion": champion,
        "sigma": sigma,
        "lambda": lam,
        "alpha": alpha,
        "lgbm_params": params,
        "lambda_scores": {k: v["pooled"]["rmse"] for k, v in lam_scores.items()},
        "alpha_scores": {k: v["pooled"]["rmse"] for k, v in alpha_scores.items()},
    }


def win_model_rolling(df: pd.DataFrame) -> pd.DataFrame:
    """The win model's champion kind on the same rolling seasons (uncalibrated), by game."""
    from tipoff.models.final import load_config, template
    from tipoff.models.train_game import rolling_validation

    cfg = load_config()
    r = rolling_validation(df, lambda: template(cfg))
    ids = pd.concat([_rows(df, (s,))["game_id"] for s in rolling_seasons()], ignore_index=True)
    return r["preds"].assign(game_id=ids.to_numpy())


def template_model(cfg: dict[str, Any], target: str) -> ScoreModel:
    c = cfg[target]
    return ScoreModel(
        target,
        c["kind"],
        lam=c.get("lambda") or 1000.0,
        alpha=c.get("alpha") or 100.0,
        lgbm_params=dict(c.get("lgbm_params") or {}),
        sigma=c["sigma"],
    )


def load_score_config() -> dict[str, Any]:
    if not SCORE_MODEL_CONFIG_PATH.exists():
        raise FileNotFoundError("Run `tipoff train --only score` first.")
    return json.loads(SCORE_MODEL_CONFIG_PATH.read_text())


def _table(target: str, sel: dict[str, Any]) -> str:
    seasons = rolling_seasons()
    res = sel["results"]
    ref = res["elo" if target == "margin" else "level"]
    lines = [
        f"| Model | {' | '.join(seasons)} | Pooled MAE | Pooled RMSE | vs baseline | "
        "Seasons better |",
        f"|---|{'---|' * len(seasons)}---|---|---|---|",
    ]
    for k, r in res.items():
        mark = "**" if k == sel["champion"] else ""
        better = sum(r["per_season"][s]["rmse"] < ref["per_season"][s]["rmse"] for s in seasons)
        lines.append(
            f"| {mark}{LABELS[k]}{mark} | "
            + " | ".join(f"{r['per_season'][s]['rmse']:.2f}" for s in seasons)
            + f" | {r['pooled']['mae']:.2f} | {r['pooled']['rmse']:.3f} | "
            + f"{r['pooled']['rmse'] - ref['pooled']['rmse']:+.3f} | {better}/{len(seasons)} |"
        )
    return "\n".join(lines)


def select(n_trials: int = 50, log_to_mlflow: bool = True) -> dict[str, Any]:
    df, feat_meta = load_features()
    df = add_last_season_total(df)
    sel = {t: select_target(df, t, n_trials) for t in TARGETS}

    # Out-of-time checks on the champions' pooled rolling predictions.
    m = sel["margin"]["results"][sel["margin"]["champion"]]["preds"]
    t = sel["total"]["results"][sel["total"]["champion"]]["preds"]
    sm, st = sel["margin"]["sigma"], sel["total"]["sigma"]
    cover = {
        "margin": float((np.abs(m["y"] - m["pred"]) <= Z80 * sm).mean()),
        "total": float((np.abs(t["y"] - t["pred"]) <= Z80 * st).mean()),
    }
    both = m.merge(t, on=["game_id", "season"], suffixes=("_m", "_t"))
    home_pred, away_pred = (
        (both["pred_t"] + both["pred_m"]) / 2,
        (both["pred_t"] - both["pred_m"]) / 2,
    )
    home_y, away_y = (both["y_t"] + both["y_m"]) / 2, (both["y_t"] - both["y_m"]) / 2
    pts = score_metrics(np.r_[home_y, away_y], np.r_[home_pred, away_pred])
    elo_m = sel["margin"]["results"]["elo"]["preds"]
    lvl = sel["total"]["results"]["level"]["preds"].merge(
        elo_m, on=["game_id", "season"], suffixes=("_t", "_m")
    )
    base_pts = score_metrics(
        np.r_[(lvl["y_t"] + lvl["y_m"]) / 2, (lvl["y_t"] - lvl["y_m"]) / 2],
        np.r_[(lvl["pred_t"] + lvl["pred_m"]) / 2, (lvl["pred_t"] - lvl["pred_m"]) / 2],
    )

    win = win_model_rolling(df).merge(m, on=["game_id", "season"])
    won = (win["y_y"] > 0).astype(int).to_numpy()
    p_margin = norm.cdf(win["pred"] / sm)
    elo_sigma = sel["margin"]["results"]["elo"]["pooled"]["rmse"]
    elo_win = elo_m.merge(win[["game_id"]], on="game_id")
    p_elo_margin = norm.cdf(elo_win["pred"] / elo_sigma)
    agree = {
        "disagree_rate": float(((win["pred"] > 0) != (win["p"] >= 0.5)).mean()),
        "disagree_rate_not_even": float(
            ((win["pred"] > 0) != (win["p"] >= 0.5))[np.abs(win["pred"]) >= 1.0].mean()
        ),
        "even_rate": float((np.abs(win["pred"]) < 1.0).mean()),
        "corr_with_win_logit": float(
            np.corrcoef(win["pred"], np.log(win["p"] / (1 - win["p"])))[0, 1]
        ),
        "margin_win_log_loss": compute_metrics(won, p_margin)["log_loss"],
        "elo_margin_win_log_loss": compute_metrics(won, p_elo_margin)["log_loss"],
        "win_model_log_loss": compute_metrics(won, win["p"].to_numpy())["log_loss"],
        "margin_pick_accuracy": float(((win["pred"] > 0) == (won == 1)).mean()),
        "win_model_accuracy": float(((win["p"] >= 0.5) == (won == 1)).mean()),
    }

    def cfg_for(target: str) -> dict[str, Any]:
        s = sel[target]
        c = ScoreModel(
            target,
            s["champion"],
            lam=s["lambda"],
            alpha=s["alpha"],
            lgbm_params=s["lgbm_params"],
            sigma=round(s["sigma"], 4),
        ).describe()
        return {
            **c,
            "lambda": s["lambda"],
            "alpha": s["alpha"],
            "lgbm_params": s["lgbm_params"],
            "rolling_rmse": {k: round(v["pooled"]["rmse"], 4) for k, v in s["results"].items()},
            "rolling_mae": {k: round(v["pooled"]["mae"], 4) for k, v in s["results"].items()},
            "coverage_80": round(cover[target], 4),
        }

    config = {
        "margin": cfg_for("margin"),
        "total": cfg_for("total"),
        "selected_on": f"rolling {rolling_seasons()[0]}..{rolling_seasons()[-1]}",
        "team_points": {
            "champion_mae": round(pts["mae"], 4),
            "baseline_mae": round(base_pts["mae"], 4),
        },
        "win_model_agreement": {k: round(v, 4) for k, v in agree.items()},
        "features_hash": feat_meta["features_hash"],
    }
    SCORE_MODEL_CONFIG_PATH.write_text(json.dumps(config, indent=2) + "\n")

    def grid(scores: dict[float, float]) -> str:
        return ", ".join(f"{k:g}: {v:.3f}" for k, v in scores.items())

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "score_selection_validation.md").write_text(
        f"# Projected score: model selection\n\n"
        f"Rolling validation {rolling_seasons()[0]}..{rolling_seasons()[-1]}: each season "
        f"predicted by a model trained only on the seasons before it ({len(m):,} games). "
        f"Champion per target = lowest pooled RMSE; the table shows RMSE per season. "
        f"The test season ({_next(VALID_SEASON)}) is not used here.\n\n"
        f"## Margin (home minus away)\n\nChampion **{LABELS[sel['margin']['champion']]}**, "
        f"sigma {sm:.2f} points. Anchored penalty by pooled RMSE: "
        f"{grid(sel['margin']['lambda_scores'])}; chosen {sel['margin']['lambda']:g}. Ridge alpha: "
        f"{grid(sel['margin']['alpha_scores'])}; chosen {sel['margin']['alpha']:g}.\n\n"
        f"{_table('margin', sel['margin'])}\n\n"
        f"## Total points\n\nChampion **{LABELS[sel['total']['champion']]}**, sigma {st:.2f} "
        f"points. Anchored penalty: {grid(sel['total']['lambda_scores'])}; chosen "
        f"{sel['total']['lambda']:g}. Ridge alpha: {grid(sel['total']['alpha_scores'])}; chosen "
        f"{sel['total']['alpha']:g}.\n\n{_table('total', sel['total'])}\n\n"
        f"## Checks\n\n"
        f"- 80% range coverage (out of time): margin {cover['margin']:.1%}, total "
        f"{cover['total']:.1%}.\n"
        f"- Each team's points: MAE {pts['mae']:.2f} (Elo margin + league level: "
        f"{base_pts['mae']:.2f}).\n"
        f"- The margin's implied win chance, Phi(margin / sigma): log loss "
        f"{agree['margin_win_log_loss']:.4f} (Elo margin {agree['elo_margin_win_log_loss']:.4f}; "
        f"the win model, uncalibrated, {agree['win_model_log_loss']:.4f}). Picks right: margin "
        f"{agree['margin_pick_accuracy']:.1%}, win model {agree['win_model_accuracy']:.1%}.\n"
        f"- Favorite differs from the win model's in {agree['disagree_rate']:.1%} of games; "
        f"{agree['even_rate']:.1%} of margins are under 1 point (shown as Even), and outside "
        f"those the favorite differs in {agree['disagree_rate_not_even']:.1%}. Correlation with "
        f"the win model's log-odds {agree['corr_with_win_logit']:.3f}.\n"
    )

    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name="phase18: score model selection"):
            mlflow.set_tags(
                {
                    "kind": "selection",
                    "phase": "18",
                    "margin_kind": sel["margin"]["champion"],
                    "total_kind": sel["total"]["champion"],
                }
            )
            mlflow.log_params(
                {
                    "n_trials": n_trials,
                    "features_hash": feat_meta["features_hash"],
                    "margin_lambda": sel["margin"]["lambda"],
                    "total_lambda": sel["total"]["lambda"],
                    "margin_alpha": sel["margin"]["alpha"],
                    "total_alpha": sel["total"]["alpha"],
                }
            )
            for target in TARGETS:
                for k, r in sel[target]["results"].items():
                    mlflow.log_metrics(
                        {
                            f"rolling_{target}_{k}_rmse": r["pooled"]["rmse"],
                            f"rolling_{target}_{k}_mae": r["pooled"]["mae"],
                        }
                    )
            mlflow.log_metrics({f"coverage80_{k}": v for k, v in cover.items()})
            mlflow.log_metrics({f"agree_{k}": v for k, v in agree.items()})
            mlflow.log_metrics(
                {"team_pts_mae": pts["mae"], "team_pts_mae_baseline": base_pts["mae"]}
            )
            mlflow.log_artifact(str(SCORE_MODEL_CONFIG_PATH))
            mlflow.log_artifact(str(REPORTS_DIR / "score_selection_validation.md"))
    return {"config": config, "selection": sel}


def _next(season: str) -> str:
    y = int(season[:4]) + 1
    return f"{y}-{(y + 1) % 100:02d}"


# --- The one-time test on 2025-26 ---------------------------------------------------------------


class TestAlreadyRunError(RuntimeError):
    pass


BOOTSTRAP = 10_000


def score_test_marker():
    return REPORTS_DIR / f"test_score_{TEST_SEASON}.json"


def _bootstrap_rmse_gap(y: np.ndarray, a: np.ndarray, b: np.ndarray) -> list[float]:
    """95% interval of RMSE(a) - RMSE(b) over games resampled with replacement (paired)."""
    rng = np.random.default_rng(SEED)
    ea, eb = (y - a) ** 2, (y - b) ** 2
    idx = rng.integers(0, len(y), size=(BOOTSTRAP, len(y)))
    gaps = np.sqrt(ea[idx].mean(axis=1)) - np.sqrt(eb[idx].mean(axis=1))
    return [float(v) for v in np.percentile(gaps, [2.5, 97.5])]


def final_test_score(force: bool = False, log_to_mlflow: bool = True) -> dict[str, Any]:
    """Refit every candidate on 2015-16..2024-25 with the settings chosen on rolling validation
    and score 2025-26. Runs once (marker file); never used to choose or tune anything."""
    marker = score_test_marker()
    if marker.exists() and not force:
        raise TestAlreadyRunError(
            f"The score test already ran ({marker.name}). Re-running it is only for a new major "
            "model version: pass --force-retest."
        )
    from tipoff.models.final import fit_calibrated
    from tipoff.models.final import load_config as load_game_config

    cfg = load_score_config()
    df, feat_meta = load_features()
    df = add_last_season_total(df)
    fit = _rows(df, seasons_through(VALID_SEASON))
    test = _rows(df, (TEST_SEASON,))

    preds: dict[str, dict[str, np.ndarray]] = {}
    metrics: dict[str, dict[str, dict[str, float]]] = {}
    for target, col in TARGETS.items():
        c = cfg[target]
        models = {b: ScoreModel(target, b) for b in BASELINES[target]}
        models |= {
            "anchored": ScoreModel(target, "anchored", lam=c["lambda"]),
            "ridge": ScoreModel(target, "ridge", alpha=c["alpha"]),
            "lgbm": ScoreModel(target, "lgbm", lgbm_params=dict(c["lgbm_params"])),
        }
        preds[target] = {k: m.fit(fit, fit[col]).predict(test) for k, m in models.items()}
        metrics[target] = {k: score_metrics(test[col], p) for k, p in preds[target].items()}

    ym, yt = test["home_margin"].to_numpy(), test["total_pts"].to_numpy()
    cm, ct = cfg["margin"]["kind"], cfg["total"]["kind"]
    pm, pt = preds["margin"][cm], preds["total"][ct]
    sm, st = cfg["margin"]["sigma"], cfg["total"]["sigma"]
    gaps = {
        "margin_vs_elo": _bootstrap_rmse_gap(ym, pm, preds["margin"]["elo"]),
        "total_vs_level": _bootstrap_rmse_gap(yt, pt, preds["total"]["level"]),
    }
    cover = {"margin": float((np.abs(ym - pm) <= Z80 * sm).mean()),
             "total": float((np.abs(yt - pt) <= Z80 * st).mean())}  # fmt: skip

    def team_pts(m: np.ndarray, t: np.ndarray) -> dict[str, float]:
        return score_metrics(np.r_[(yt + ym) / 2, (yt - ym) / 2], np.r_[(t + m) / 2, (t - m) / 2])

    pts = team_pts(pm, pt)
    base_pts = team_pts(preds["margin"]["elo"], preds["total"]["level"])

    # The margin's implied win chance next to the win model (its champion, refit the same way).
    game_cfg = load_game_config()
    win_fit = make_split(df, "fit", seasons_through(VALID_SEASON))
    win_test = make_split(df, "test", (TEST_SEASON,))
    p_win = fit_calibrated(game_cfg, df, game_cfg["kind"], win_fit, VALID_SEASON).predict_proba(
        win_test.X
    )
    won = (ym > 0).astype(int)
    elo_sigma = cfg["margin"]["rolling_rmse"]["elo"]
    agree = {
        "margin_win_log_loss": compute_metrics(won, norm.cdf(pm / sm))["log_loss"],
        "elo_margin_win_log_loss": compute_metrics(
            won, norm.cdf(preds["margin"]["elo"] / elo_sigma)
        )["log_loss"],
        "win_model_log_loss": compute_metrics(won, p_win)["log_loss"],
        "margin_pick_accuracy": float(((pm > 0) == (won == 1)).mean()),
        "win_model_accuracy": float(((p_win >= 0.5) == (won == 1)).mean()),
        "disagree_rate": float(((pm > 0) != (p_win >= 0.5)).mean()),
        "disagree_rate_not_even": float(((pm > 0) != (p_win >= 0.5))[np.abs(pm) >= 1.0].mean()),
        "even_rate": float((np.abs(pm) < 1.0).mean()),
    }

    result = {
        "ran_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "test_season": TEST_SEASON,
        "n_games": len(test),
        "features_hash": feat_meta["features_hash"],
        "champions": {"margin": cm, "total": ct},
        "metrics": metrics,
        "rmse_gap_ci95": gaps,
        "coverage_80": cover,
        "team_points": {"champion": pts, "baseline": base_pts},
        "win_model_agreement": agree,
    }
    marker.write_text(json.dumps(result, indent=2) + "\n")

    def table(target: str) -> str:
        rows = ["| Model | MAE | RMSE | Bias |", "|---|---|---|---|"]
        for k, v in metrics[target].items():
            mark = "**" if k == result["champions"][target] else ""
            rows.append(f"| {mark}{LABELS[k]}{mark} | {v['mae']:.2f} | {v['rmse']:.3f} | "
                        f"{v['bias']:+.2f} |")  # fmt: skip
        return "\n".join(rows)

    def ci(g: list[float]) -> str:
        return f"[{g[0]:+.3f}, {g[1]:+.3f}]"

    (REPORTS_DIR / f"test_score_{TEST_SEASON}.md").write_text(
        f"# Projected score: test {TEST_SEASON} (run once)\n\n"
        f"Every candidate refit on 2015-16..{VALID_SEASON} ({len(fit):,} games) with the "
        f"settings chosen on rolling validation, then scored once on every {TEST_SEASON} "
        f"regular-season game ({len(test):,}). Nothing was chosen or tuned on these numbers.\n\n"
        f"## Margin\n\n{table('margin')}\n\nRMSE gap vs the Elo margin, paired bootstrap "
        f"({BOOTSTRAP:,} resamples): {ci(gaps['margin_vs_elo'])}.\n\n"
        f"## Total\n\n{table('total')}\n\nRMSE gap vs the league scoring level: "
        f"{ci(gaps['total_vs_level'])}.\n\n"
        f"## Checks\n\n"
        f"- 80% range coverage (sigma from rolling validation): margin {cover['margin']:.1%}, "
        f"total {cover['total']:.1%}.\n"
        f"- Each team's points: MAE {pts['mae']:.2f} (Elo margin + league level "
        f"{base_pts['mae']:.2f}).\n"
        f"- The margin's implied win chance: log loss {agree['margin_win_log_loss']:.4f} "
        f"(Elo margin {agree['elo_margin_win_log_loss']:.4f}; the win model, calibrated, "
        f"{agree['win_model_log_loss']:.4f}). Picks right: margin "
        f"{agree['margin_pick_accuracy']:.1%}, win model {agree['win_model_accuracy']:.1%}.\n"
        f"- Favorite differs from the win model's in {agree['disagree_rate']:.1%} of games; "
        f"{agree['even_rate']:.1%} are under 1 point (Even), outside those "
        f"{agree['disagree_rate_not_even']:.1%}.\n"
    )
    if log_to_mlflow:
        setup_mlflow(EXPERIMENT)
        with mlflow.start_run(run_name=f"phase18: score test {TEST_SEASON}"):
            mlflow.set_tags({"kind": "test", "phase": "18", "margin_kind": cm, "total_kind": ct})
            mlflow.log_params({"test_season": TEST_SEASON, "n_test": len(test),
                               "features_hash": feat_meta["features_hash"]})  # fmt: skip
            for target in TARGETS:
                for k, v in metrics[target].items():
                    mlflow.log_metrics({f"test_{target}_{k}_{m}": x for m, x in v.items()})
            mlflow.log_metrics({f"test_coverage80_{k}": v for k, v in cover.items()})
            mlflow.log_metrics({f"test_agree_{k}": v for k, v in agree.items()})
            mlflow.log_artifact(str(marker))
    return result


# --- The champion: fit on every completed game, registered as tipoff-score@champion -------------

REGISTERED_MODEL = "tipoff-score"


class TipoffScoreModel(mlflow.pyfunc.PythonModel):
    """MLflow wrapper: ``predict`` returns the projected score; ``score_pair`` is the ScorePair."""

    def load_context(self, context) -> None:
        import joblib

        self.score_pair: ScorePair = joblib.load(context.artifacts["score_pair"])

    def predict(self, context, model_input: pd.DataFrame, params=None) -> pd.DataFrame:
        return self.score_pair.predict(model_input)


def champion_pair(cfg: dict[str, Any] | None = None) -> ScorePair:
    """An unfitted ScorePair with the selected settings."""
    cfg = cfg or load_score_config()
    return ScorePair(template_model(cfg, "margin"), template_model(cfg, "total"))


def fit_rows(df: pd.DataFrame) -> pd.DataFrame:
    """Completed games from the first training season on."""
    in_window = df["season"].map(season_start_year) >= season_start_year(FIRST_SEASON)
    return df[df["played"] & in_window]


def train_score_champion() -> dict[str, Any]:
    """Fit the selected margin and total models on every completed game to date and register them
    as tipoff-score@champion."""
    import tempfile
    from pathlib import Path

    import joblib

    cfg = load_score_config()
    df, feat_meta = load_features()
    rows = fit_rows(df)
    pair = champion_pair(cfg).fit(rows, rows["home_margin"], rows["total_pts"])
    through = str(rows["game_date"].max().date())

    setup_mlflow(EXPERIMENT)
    client = mlflow.MlflowClient()
    with mlflow.start_run(run_name=f"score champion through {through}") as run:
        mlflow.set_tags({"kind": "champion", "phase": "18", "margin_kind": cfg["margin"]["kind"],
                         "total_kind": cfg["total"]["kind"]})  # fmt: skip
        mlflow.log_params({"trained_through": through, "n_train": len(rows),
                           "features_hash": feat_meta["features_hash"],
                           "margin_sigma": cfg["margin"]["sigma"],
                           "total_sigma": cfg["total"]["sigma"]})  # fmt: skip
        fitted = pair.predict(rows)
        mlflow.log_metrics({
            "train_margin_rmse": score_metrics(rows["home_margin"], fitted["margin"])["rmse"],
            "train_total_rmse": score_metrics(rows["total_pts"], fitted["total"])["rmse"],
        })  # fmt: skip
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "score_pair.joblib"
            joblib.dump(pair, path)
            mlflow.pyfunc.log_model(name="model", python_model=TipoffScoreModel(),
                                    artifacts={"score_pair": str(path)},
                                    input_example=rows.head(3))  # fmt: skip
        mlflow.log_artifact(str(SCORE_MODEL_CONFIG_PATH))
    version = mlflow.register_model(f"runs:/{run.info.run_id}/model", REGISTERED_MODEL)
    for key, value in {"features_hash": feat_meta["features_hash"], "trained_through": through,
                       "margin_kind": cfg["margin"]["kind"],
                       "total_kind": cfg["total"]["kind"]}.items():  # fmt: skip
        client.set_model_version_tag(REGISTERED_MODEL, version.version, key, value)
    client.set_registered_model_alias(REGISTERED_MODEL, "champion", version.version)
    return {"version": version.version, "run_id": run.info.run_id, "through": through,
            "n_train": len(rows)}  # fmt: skip


def load_score_champion() -> tuple[ScorePair, dict[str, Any]]:
    """The registered champion ScorePair and its provenance (model_version ``score-vN``)."""
    setup_mlflow(EXPERIMENT)
    client = mlflow.MlflowClient()
    mv = client.get_model_version_by_alias(REGISTERED_MODEL, "champion")
    pyfunc = mlflow.pyfunc.load_model(f"models:/{REGISTERED_MODEL}@champion")
    run = client.get_run(mv.run_id)
    return pyfunc.unwrap_python_model().score_pair, {
        "model_version": f"score-v{mv.version}",
        "run_id": mv.run_id,
        "trained_at": datetime.fromtimestamp(run.info.start_time / 1000, tz=UTC),
        "trained_through": mv.tags.get("trained_through"),
    }

"""Phase 21: set and check the monitoring rules on seasons the models never trained on.

History: the win chance and the projected score from the weekly walk-forward backfills (as
published), 2017-18..2024-25, regular season and postseason; the player projections fit once per
season on every earlier season (on 2024-25 this matches the weekly walk-forward within 0.01 of
points error). 2025-26 is reported as a check only; nothing is set from it.

The prediction check's bounds come from this history (just outside everything in it). The
results check's rule is the strictest of the settings tried that never fires on it. Breaks, from
each season's first January game: win chances flat at 50% or on the wrong games (shuffled within
each day), the margin at zero or on the wrong games, the total 15 points high or on the wrong
games, player stats at 50% or on the wrong players.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pandas as pd

from tipoff.config import DATA_DIR, REPORTS_DIR
from tipoff.publish.monitor import (
    LABELS,
    MONITOR_CONFIG_PATH,
    MONITORS,
    PAIRS,
    PLAYER_MONITORS,
    Rule,
    Settings,
    alert_episodes,
    bounds_from,
    daily_z,
    gaps_for,
    outside,
    pairs,
    prediction_stats,
)

HISTORY_DIR = DATA_DIR / "monitor"
HISTORY_SEASONS = tuple(f"{y}-{(y + 1) % 100:02d}" for y in range(2017, 2025))
CHECK_SEASON = "2025-26"
CHECK_SEASONS = (HISTORY_SEASONS[-1], CHECK_SEASON)  # the window carries over from 2024-25
REPORT_PATH = REPORTS_DIR / "monitor_validation.md"
FIRST_RULE = Rule(window=200, z=1.645, days=7)  # the rule first planned (2026-12-12)
RULES_TRIED = [Rule(w, z, d) for w in (50, 100, 200) for z in (1.645, 2.326, 3.09)
               for d in (3, 5, 7)]  # fmt: skip


# --- history -------------------------------------------------------------------------------


def build_win(seasons: tuple[str, ...]) -> pd.DataFrame:
    from tipoff.predict.backfill import backfill_postseason, backfill_predictions

    s = list(seasons)
    w = pd.concat([backfill_predictions(s, "hist").assign(season_type="regular"),
                   backfill_postseason(s, "hist")], ignore_index=True)  # fmt: skip
    return w[["game_id", "season", "season_type", "game_date", "home_win_prob",
              "elo_home_win_prob", "home_win"]]  # fmt: skip


def build_score(seasons: tuple[str, ...]) -> pd.DataFrame:
    from tipoff.predict.backfill import backfill_postseason_scores, backfill_scores

    s = list(seasons)
    d = pd.concat([backfill_scores(s, "hist"), backfill_postseason_scores(s, "hist")],
                  ignore_index=True)  # fmt: skip
    d = d.rename(columns={"home_margin_actual": "margin_actual"})
    return d[["game_id", "season", "game_date", "margin", "elo_margin", "margin_actual", "total",
              "level_total", "total_actual"]]  # fmt: skip


def build_players(seasons: tuple[str, ...]) -> pd.DataFrame:
    """Each season's top-8 projections from the player recipe fit on every earlier season."""
    from tipoff.features.players import FEATURE_COLUMNS
    from tipoff.models.players import STATS, from_config, load_config, load_player_features
    from tipoff.predict.players import top_players

    cfg = load_config()
    df, _ = load_player_features()
    out = []
    for season in seasons:
        past = df[(df["season"] < season) & df["played"] & df["in_scope"]]
        now = df[(df["season"] == season) & df["played"] & df["in_scope"]]
        if now.empty:
            continue
        model = from_config(cfg).fit(past[FEATURE_COLUMNS], past[["minutes", *STATS]])
        top = top_players(now, model.predict(now[FEATURE_COLUMNS]))
        cols = {"game_id": top["game_id"], "season": season, "game_date": top["game_date"],
                "player_id": top["player_id"]}  # fmt: skip
        for s in STATS:
            cols |= {s: top[f"proj_{s}"], f"{s}_l10": top[f"{s}_l10"], f"actual_{s}": top[s]}
        out.append(pd.DataFrame(cols))
    return pd.concat(out, ignore_index=True)


BUILDERS: dict[str, Callable[[tuple[str, ...]], pd.DataFrame]] = {
    "win": build_win, "score": build_score, "players": build_players,
}  # fmt: skip


def load_history(name: str, seasons: tuple[str, ...], refresh: bool = False) -> pd.DataFrame:
    path = HISTORY_DIR / f"{name}_{seasons[0]}_{seasons[-1]}.parquet"
    if path.exists() and not refresh:
        return pd.read_parquet(path)
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)
    d = BUILDERS[name](seasons)
    d.to_parquet(path, index=False)
    return d


def frames_for(seasons: tuple[str, ...], refresh: bool = False) -> dict[str, pd.DataFrame]:
    win, score, players = (load_history(n, seasons, refresh) for n in ("win", "score", "players"))
    return {"win": win, "margin": score, "total": score,
            **{m: players for m in PLAYER_MONITORS}}  # fmt: skip


# --- breaks --------------------------------------------------------------------------------


def _january(d: pd.DataFrame) -> pd.Series:
    start = d["season"].map(lambda s: pd.Timestamp(f"{s[:4]}-12-31") + pd.Timedelta(days=1))
    return pd.to_datetime(d["game_date"]) >= start


def _shuffle_within_days(d: pd.DataFrame, col: str, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    d = d.copy()
    for idx in d[_january(d)].groupby("game_date").groups.values():
        idx = list(idx)
        d.loc[idx, col] = d.loc[rng.permutation(idx), col].to_numpy()
    return d


def _set(d: pd.DataFrame, col: str, fn) -> pd.DataFrame:
    d = d.copy()
    m = _january(d)
    d.loc[m, col] = fn(d.loc[m, col])
    return d


def breaks(monitor: str, df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    col = PAIRS[monitor][0]
    wrong = _shuffle_within_days(df, col)
    if monitor == "win":
        return {"flat at 50%": _set(df, col, lambda s: 0.5 + 0 * s), "on the wrong games": wrong}
    if monitor == "margin":
        return {"zero": _set(df, col, lambda s: 0 * s), "on the wrong games": wrong}
    if monitor == "total":
        return {"15 points high": _set(df, col, lambda s: s + 15), "on the wrong games": wrong}
    return {"at 50%": _set(df, col, lambda s: s * 0.5), "on the wrong players": wrong}


# --- checks over a history -----------------------------------------------------------------


def _season_map(df: pd.DataFrame) -> pd.Series:
    d = df.assign(game_date=pd.to_datetime(df["game_date"]))
    return d.drop_duplicates("game_date").set_index("game_date")["season"]


def _starts(df: pd.DataFrame) -> dict[str, pd.Timestamp]:
    d = pd.to_datetime(df.loc[_january(df), "game_date"])
    return d.groupby(df.loc[_january(df), "season"]).min().to_dict()


def results_days_to_catch(df: pd.DataFrame, monitor: str, rule: Rule) -> dict[str, int | None]:
    z = daily_z(gaps_for(monitor, df), rule)
    z["season"] = z["game_date"].map(_season_map(df))
    out = {}
    for season, start in _starts(df).items():
        after = z[(z["season"] == season) & (z["game_date"] >= start)]["z"].to_numpy()
        run, found = 0, None
        for i, v in enumerate(after):
            run = run + 1 if v > rule.z else 0
            if run >= rule.days:
                found = i + 1
                break
        out[season] = found
    return out


def prediction_alert_days(df: pd.DataFrame, monitor: str, settings: Settings) -> pd.DataFrame:
    stats = prediction_stats(pairs(monitor, df), settings.days, settings.min_games)
    b = settings.bounds[monitor]
    stats["problems"] = [outside(r, b) for _, r in stats.iterrows()]
    stats["season"] = stats["game_date"].map(_season_map(df))
    return stats


def prediction_days_to_catch(df: pd.DataFrame, monitor: str,
                             settings: Settings) -> dict[str, int | None]:  # fmt: skip
    stats = prediction_alert_days(df, monitor, settings)
    out = {}
    for season, start in _starts(df).items():
        after = stats[(stats["season"] == season) & (stats["game_date"] >= start)]
        hits = np.flatnonzero(after["problems"].map(bool).to_numpy())
        out[season] = int(hits[0]) + 1 if len(hits) else None
    return out


def rule_scan(frames: dict[str, pd.DataFrame]) -> list[dict]:
    """Every rule tried: past alerts per monitor, and the slowest catch of a flat or zeroed
    model (game days; None = some season never caught)."""
    out = []
    for rule in RULES_TRIED:
        alerts = {m: len(alert_episodes(gaps_for(m, frames[m]), rule)) for m in MONITORS}
        slowest = {}
        for m in ("win", "margin"):
            broken = next(iter(breaks(m, frames[m]).values()))
            days = results_days_to_catch(broken, m, rule).values()
            slowest[m] = None if None in days else max(days)
        out.append({"rule": rule, "alerts": alerts, "slowest": slowest})
    return out


def choose_rule(scan: list[dict]) -> Rule:
    """The quickest of the rules that never fire on the history (by the slowest catch of a flat
    win model, then of a zeroed margin)."""
    quiet = [s for s in scan if not any(s["alerts"].values())
             and all(v is not None for v in s["slowest"].values())]  # fmt: skip
    best = min(quiet, key=lambda s: (s["slowest"]["win"], s["slowest"]["margin"]))
    return best["rule"]


def check(refresh: bool = False) -> dict:
    hist = frames_for(HISTORY_SEASONS, refresh)
    chk = frames_for(CHECK_SEASONS, refresh)
    settings = Settings()
    settings.bounds = {
        m: bounds_from(
            prediction_stats(pairs(m, hist[m]), settings.days, settings.min_games),
            use_corr=m != "total",
        )  # the level is one number a day
        for m in MONITORS
    }
    scan = rule_scan(hist)
    settings.rule = choose_rule(scan)
    rows = {}
    for m in MONITORS:
        cstats = prediction_alert_days(chk[m], m, settings)
        cstats = cstats[cstats["season"] == CHECK_SEASON]
        rows[m] = {
            "results_alerts": alert_episodes(gaps_for(m, hist[m]), settings.rule),
            "first_rule_alerts": alert_episodes(gaps_for(m, hist[m]), FIRST_RULE),
            "check_results_alerts": [
                e
                for e in alert_episodes(gaps_for(m, chk[m]), settings.rule)
                if e["until"] >= f"{CHECK_SEASON[:4]}-10-01"
            ],
            "check_prediction_alerts": cstats[cstats["problems"].map(bool)],
            "breaks": {
                name: {
                    "predictions": prediction_days_to_catch(d, m, settings),
                    "results": results_days_to_catch(d, m, settings.rule),
                }
                for name, d in breaks(m, hist[m]).items()
            },
        }
    return {"settings": settings, "scan": scan, "monitors": rows}


# --- report --------------------------------------------------------------------------------


def _days(d: dict[str, int | None]) -> str:
    vals = list(d.values())
    caught = [v for v in vals if v is not None]
    if not caught:
        return "never"
    text = f"{min(caught)}-{max(caught)}" if min(caught) != max(caught) else str(caught[0])
    missed = len(vals) - len(caught)
    return text + (f", missed in {missed} of {len(vals)}" if missed else "")


def _episodes(eps: list[dict]) -> str:
    return ", ".join(f"{e['fired']} ({e['days']} game days)" for e in eps) or "none"


def write_report(res: dict, path: Path = REPORT_PATH) -> str:
    s: Settings = res["settings"]
    r = s.rule
    first = {m: v["first_rule_alerts"] for m, v in res["monitors"].items()}
    lines = [
        "# Model monitoring: both checks on past seasons",
        "",
        f"History: {HISTORY_SEASONS[0]}..{HISTORY_SEASONS[-1]}, regular season and postseason. "
        "The win chance and projected score from the weekly walk-forward backfills (as "
        "published); the player projections fit once per season on every earlier season (on "
        "2024-25 within 0.01 of the weekly walk-forward's points error). "
        f"{CHECK_SEASON} is a check only; nothing was set from it.",
        "",
        "## Why two checks",
        "",
        f"The rule first planned (last {FIRST_RULE.window} games, one-sided z > {FIRST_RULE.z}, "
        f"{FIRST_RULE.days} game days in a row) fired on the history: "
        + "; ".join(f"{LABELS[m]}: {_episodes(e)}" for m, e in first.items() if e)
        + ". Those were real dips (the model trailing Elo for a month), and the rule was slow: "
        "single games are noisy, so a 200-game window takes weeks to notice even a model stuck at "
        "50%. Pipeline breaks show up in the predictions themselves, the same day, so the "
        "prediction check handles those and the results check is kept strict enough to stay "
        "quiet (the user's decision, 2026-12-12).",
        "",
        "## Prediction check",
        "",
        f"Over the last {s.days} game days of published predictions (at least {s.min_games}): "
        "the correlation of the model with its baseline (win chances on the log-odds scale), "
        "the mean shift (model - baseline) and the model's spread. Bounds: 0.05 below the "
        "lowest correlation in the history, 10% of the shift's range beyond either end, 80% of "
        "the lowest spread. So by construction it never fires on the history.",
        "",
        "| Model | Agreement at least | Shift within | Spread at least |",
        "|---|---:|---:|---:|",
    ]
    for m, b in s.bounds.items():
        corr = "-" if b.corr_min is None else f"{b.corr_min:.2f}"
        lines.append(f"| {LABELS[m]} | {corr} | {b.shift_lo:+.2f}..{b.shift_hi:+.2f} | "
                     f"{b.spread_min:.2f} |")  # fmt: skip
    lines += [
        "",
        "## Results check",
        "",
        "Every graded game: the model's error minus its baseline's (log loss for the win chance, "
        "squared error for the score, absolute error per player averaged per game). Rules tried "
        "(window, z, game days in a row), with alerts on the history and the slowest catch of a "
        "win chance flat at 50% / a margin of zero across the eight seasons:",
        "",
        "| Window | z | Days | Alerts on the history | Flat win chance | Zero margin |",
        "|---:|---:|---:|---|---:|---:|",
    ]
    for row in res["scan"]:
        a = ", ".join(f"{m} {n}" for m, n in row["alerts"].items() if n) or "none"
        sw, sm = (("never" if row["slowest"][k] is None else row["slowest"][k])
                  for k in ("win", "margin"))  # fmt: skip
        mark = "**" if row["rule"] == r else ""
        lines.append(f"| {mark}{row['rule'].window}{mark} | {mark}{row['rule'].z}{mark} | "
                     f"{mark}{row['rule'].days}{mark} | {a} | {sw} | {sm} |")  # fmt: skip
    lines += [
        "",
        f"Chosen: the quickest of the quiet rules, **last {r.window} games, z > {r.z}, {r.days} "
        "game days in a row**.",
        "",
        "## Catching breaks",
        "",
        "Each break starts at the season's first January game; game days until each check fires, "
        f"range across the {len(HISTORY_SEASONS)} seasons.",
        "",
        "| Model | Break | Prediction check | Results check |",
        "|---|---|---:|---:|",
    ]
    for m, v in res["monitors"].items():
        for name, d in v["breaks"].items():
            lines.append(f"| {LABELS[m]} | {name} | {_days(d['predictions'])} | "
                         f"{_days(d['results'])} |")  # fmt: skip
    lines += ["", f"## {CHECK_SEASON} (check)", ""]
    for m, v in res["monitors"].items():
        pa = v["check_prediction_alerts"]
        ptext = "none" if pa.empty else ", ".join(
            f"{pd.Timestamp(d).date()} ({'; '.join(p)})"
            for d, p in zip(pa["game_date"], pa["problems"], strict=True))  # fmt: skip
        lines.append(f"- {LABELS[m]}: prediction check alerts {ptext}; results check alerts "
                     f"{_episodes(v['check_results_alerts'])}.")  # fmt: skip
    text = "\n".join(lines) + "\n"
    path.write_text(text)
    return text


def save_settings(res: dict, path: Path = MONITOR_CONFIG_PATH) -> None:
    cfg = _rounded(res["settings"].to_dict())
    cfg["checked_on"] = f"{HISTORY_SEASONS[0]}..{HISTORY_SEASONS[-1]}"
    cfg["report"] = "ml/reports/monitor_validation.md"
    path.write_text(json.dumps(cfg, indent=2) + "\n")


def _rounded(v):
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, dict):
        return {k: _rounded(x) for k, x in v.items()}
    return v

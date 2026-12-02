"""Backtest the season simulator on past seasons.

For each season in ``BACKTEST_SEASONS`` (82 games and the play-in, all validation seasons for the
game model: the test season 2025-26 is never used to choose anything here), the simulator runs as
of the 1st of each month from November to April, from the games played by then. Its chances are
scored against what happened:

- **playoffs:** played in the playoffs (top 6, or through the play-in);
- **top6:** in the playoffs without playing in the play-in;
- **conf_finals:** reached the conference finals (round 3 of the playoffs);
- **title:** won the last game of the Finals.

Next to two baselines: the same simulation with every team rated the same (``flat``: only the
standings so far and home court), and itself without in-season rating updates (``cold``). The
lowest pooled Brier score on the "playoffs" event chooses hot vs cold.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

from tipoff.config import REPORTS_DIR, TEST_SEASON
from tipoff.features.elo import EloParams
from tipoff.seasons import season_start_year
from tipoff.simulate.season import SimConfig, simulate_season

BACKTEST_SEASONS = ("2021-22", "2022-23", "2023-24", "2024-25")
MONTHS = (11, 12, 1, 2, 3, 4)
EVENTS = {"playoffs": "playoff_prob", "top6": "top6_prob", "conf_finals": "conf_finals_prob",
          "title": "title_prob"}  # fmt: skip
CONFIGS = {
    "hot": SimConfig(n_sims=4000, hot=True),
    "cold": SimConfig(n_sims=4000, hot=False),
    "flat": SimConfig(n_sims=4000, flat=True),
}
EPS = 1e-3


def outcomes(history: pd.DataFrame, season: str) -> pd.DataFrame:
    """team_id -> 0/1 for every event, from the season's play-in and playoff games."""
    g = history[history["season"] == season]
    reg = g[g["season_type"] == "regular"]
    teams = sorted(set(reg["home_team_id"]) | set(reg["away_team_id"]))

    def in_games(df: pd.DataFrame) -> set[int]:
        return set(df["home_team_id"]) | set(df["away_team_id"])

    po = g[g["season_type"] == "playoffs"]
    playin = in_games(g[g["season_type"] == "playin"])
    playoffs = in_games(po)
    conf_finals = in_games(po[po["game_id"].str[7] == "3"])
    last = po.sort_values(["game_date", "game_id"]).iloc[-1]
    champ = last["home_team_id"] if last["home_pts"] > last["away_pts"] else last["away_team_id"]
    return pd.DataFrame({
        "team_id": teams,
        "playoffs": [t in playoffs for t in teams],
        "top6": [t in playoffs and t not in playin for t in teams],
        "conf_finals": [t in conf_finals for t in teams],
        "title": [t == champ for t in teams],
    }).astype({e: int for e in EVENTS})  # fmt: skip


def as_of_dates(season: str) -> list[date]:
    y = season_start_year(season)
    return [date(y if m >= 10 else y + 1, m, 1) for m in MONTHS]


def run(history: pd.DataFrame, seasons: tuple[str, ...] = BACKTEST_SEASONS,
        configs: dict[str, SimConfig] | None = None,
        params: EloParams | None = None, allow_test: bool = False) -> pd.DataFrame:  # fmt: skip
    """One row per (config, season, as_of, team) with the chances and what happened."""
    if TEST_SEASON in seasons and not allow_test:
        raise ValueError(f"{TEST_SEASON} is the test season; the backtest never uses it")
    configs = configs or CONFIGS
    params = params or EloParams.load()
    rows = []
    for season in seasons:
        truth = outcomes(history, season).set_index("team_id")
        schedule = history[(history["season"] == season) & (history["season_type"] == "regular")]
        for as_of in as_of_dates(season):
            for name, cfg in configs.items():
                out = simulate_season(history, schedule, season, as_of, params, cfg)
                out = out.join(truth, on="team_id")
                rows.append(out.assign(config=name, season=season, as_of=as_of))
    return pd.concat(rows, ignore_index=True)


def score(preds: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Brier score and log loss per event, grouped by ``by``."""
    out = []
    for keys, g in preds.groupby(by):
        row = dict(zip(by, keys if isinstance(keys, tuple) else (keys,), strict=True))
        for event, col in EVENTS.items():
            p, y = g[col].clip(EPS, 1 - EPS).to_numpy(), g[event].to_numpy()
            row[f"{event}_brier"] = float(np.mean((p - y) ** 2))
            row[f"{event}_logloss"] = float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
        out.append(row)
    return pd.DataFrame(out)


def choose(pooled: pd.DataFrame) -> str:
    """hot or cold, by the pooled Brier score on making the playoffs."""
    elo = pooled[pooled["config"].isin(["hot", "cold"])]
    return str(elo.sort_values("playoffs_brier").iloc[0]["config"])


def report(preds: pd.DataFrame, path=REPORTS_DIR / "season_sim_validation.md") -> dict:
    pooled = score(preds, ["config"])
    months = preds.assign(month=pd.to_datetime(preds["as_of"]).dt.month)
    by_month = score(months, ["config", "month"])
    by_season = score(preds, ["config", "season"])
    chosen = choose(pooled)
    n = preds.groupby("config").size().iloc[0]

    def table(df: pd.DataFrame, keys: list[str]) -> str:
        cols = keys + [f"{e}_brier" for e in EVENTS]
        head = "| " + " | ".join(keys + [f"{e} (Brier)" for e in EVENTS]) + " |"
        sep = "|" + "---|" * len(cols)
        lines = [head, sep]
        for r in df[cols].itertuples(index=False):
            lines.append("| " + " | ".join(f"{v:.4f}" if isinstance(v, float) else str(v)
                                           for v in r) + " |")  # fmt: skip
        return "\n".join(lines)

    month_order = {m: i for i, m in enumerate(MONTHS)}
    by_month = by_month.sort_values(["month", "config"], key=lambda s: s.map(month_order)
                                    if s.name == "month" else s)  # fmt: skip
    cfg = CONFIGS[chosen]
    text = (
        "# Season simulator: backtest\n\n"
        f"Seasons {', '.join(BACKTEST_SEASONS)} (82 games with the play-in), simulated as of the "
        f"1st of each month from November to April ({n:,} team-dates per config, "
        f"{cfg.n_sims:,} simulations each). {TEST_SEASON} is the test season and isn't used. "
        "Lower is better. **flat** rates every team the same (standings so far plus home court); "
        "**cold** uses today's Elo ratings for every remaining game; **hot** also updates them "
        "after each simulated game.\n\n"
        f"Chosen for the daily job: **{chosen}** (lowest pooled Brier on making the playoffs).\n\n"
        "## Pooled\n\n" + table(pooled, ["config"]) + "\n\n"
        "## By month\n\n" + table(by_month, ["month", "config"]) + "\n\n"
        "## By season\n\n" + table(by_season, ["season", "config"]) + "\n"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return {"chosen": chosen, "pooled": pooled, "by_month": by_month, "by_season": by_season}


def final_report_path():
    return REPORTS_DIR / f"season_sim_test_{TEST_SEASON}.md"


def evaluate_test_season(history: pd.DataFrame, chosen: str, force: bool = False) -> pd.DataFrame:
    """The one-time look at the test season, with the configuration already chosen."""
    path = final_report_path()
    if path.exists() and not force:
        raise RuntimeError(f"{path.name} exists: the test season is evaluated once")
    configs = {chosen: CONFIGS[chosen], "flat": CONFIGS["flat"]}
    preds = run(history, (TEST_SEASON,), configs, allow_test=True)
    pooled = score(preds, ["config"])
    cols = ["config"] + [f"{e}_brier" for e in EVENTS]
    lines = ["| " + " | ".join(["config"] + [f"{e} (Brier)" for e in EVENTS]) + " |",
             "|" + "---|" * len(cols)]  # fmt: skip
    for r in pooled[cols].itertuples(index=False):
        lines.append("| " + " | ".join(f"{v:.4f}" if isinstance(v, float) else str(v)
                                       for v in r) + " |")  # fmt: skip
    path.write_text(
        f"# Season simulator: test season {TEST_SEASON}\n\n"
        f"Run once, after **{chosen}** was chosen on {', '.join(BACKTEST_SEASONS)}; nothing was "
        "changed after it. Same protocol as the backtest (the 1st of each month, November to "
        "April).\n\n" + "\n".join(lines) + "\n"
    )
    return pooled

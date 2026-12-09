"""Assemble the game-level feature table: one row per regular-season game.

Columns:
- keys: game_id, season, season_type, game_date, home_team_id, away_team_id, is_neutral, played
- target: home_win (missing for games not yet played)
- features (FEATURE_COLUMNS): home-minus-away differences plus a few raw values
- projected score (Phase 18): targets SCORE_TARGETS (home margin, total points; missing for games
  not yet played) and SCORE_FEATURE_COLUMNS (the league's scoring level, home-plus-away sums)

The same code builds rows for scheduled games (pass ``upcoming``), so training and prediction
features can't drift apart. All inputs to a row come from earlier dates
(see tests/test_no_leakage.py).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from tipoff.config import FEATURES_DIR, FIRST_SEASON, STAGED_DIR
from tipoff.features.availability import availability_features
from tipoff.features.columns import (
    DIFF_SOURCES,
    FEATURE_COLUMNS,
    KEY_COLUMNS,
    LEAGUE_LEVEL_GAMES,
    RAW_SOURCES,
    SCORE_FEATURE_COLUMNS,
    SCORE_TARGETS,
    SUM_SOURCES,
    TARGET,
)
from tipoff.features.elo import EloParams, run_elo
from tipoff.features.injury import injury_features
from tipoff.features.lineup import lineup_pairs, strength_from_pairs
from tipoff.features.schedule import schedule_features
from tipoff.features.schemas import GameFeatures
from tipoff.features.team_form import team_form
from tipoff.features.timeline import prepare_games, team_timeline
from tipoff.seasons import POSTSEASON_TYPES, season_start_year


def team_level_features(
    tl: pd.DataFrame,
    player_games: pd.DataFrame,
    injuries: pd.DataFrame | None = None,
    play_probs: dict[str, float] | None = None,
) -> pd.DataFrame:
    """All pre-game team features, one row per team-game (aligned with ``tl``). ``injuries`` is
    one snapshot of the staged injury report (None: no report, the injury inputs are 0)."""
    return _team_level(tl, player_games, injuries, play_probs)[0]


def _team_level(tl, player_games, injuries, play_probs):
    """Team features plus the injury report's per-player rows (game_id, team_id, player_id,
    lost, back) for the player features (None without a report)."""
    tl = tl.reset_index(drop=True)
    pairs = lineup_pairs(tl, player_games)
    lineup = pd.DataFrame({"lineup_strength": strength_from_pairs(pairs, len(tl))})
    collected: list[pd.DataFrame] = []
    inj = injury_features(tl, player_games, pairs, injuries, play_probs, players_out=collected)
    parts = [team_form(tl), schedule_features(tl), availability_features(tl, player_games),
             lineup, inj]  # fmt: skip
    feats = pd.concat(parts, axis=1)
    ir_players = None
    if collected:
        c = collected[0]
        at = c["row"].to_numpy()
        ir_players = pd.DataFrame({
            "game_id": tl["game_id"].to_numpy()[at], "team_id": tl["team_id"].to_numpy()[at],
            "player_id": c["player_id"].to_numpy(), "lost": c["lost"].to_numpy(),
            "back": c["back"].to_numpy(),
        })  # fmt: skip
    return pd.concat([tl[["game_id", "team_id", "game_date"]], feats], axis=1), ir_players


@dataclass
class Tables:
    """Intermediate tables shared by the game and player feature builders."""

    games: pd.DataFrame  # played + scheduled games
    tl: pd.DataFrame  # one row per team-game (team_timeline)
    team: pd.DataFrame  # pre-game team features, indexed by (game_id, team_id)
    elo: pd.DataFrame  # pre-game Elo, indexed by game_id
    injuries: pd.DataFrame | None = None  # the injury report snapshot used (None: no reports)
    ir_players: pd.DataFrame | None = None  # its per-player rows (features/injury.py)


def build_tables(
    staged_games: pd.DataFrame,
    team_games: pd.DataFrame,
    player_games: pd.DataFrame,
    upcoming: pd.DataFrame | None = None,
    elo_params: EloParams | None = None,
    injuries: pd.DataFrame | None = None,
) -> Tables:
    games = prepare_games(staged_games, upcoming)
    tl = team_timeline(games, team_games)
    team, ir_players = _team_level(tl, player_games, injuries, None)
    team = team.set_index(["game_id", "team_id"])
    elo = run_elo(games, elo_params or EloParams.load()).set_index("game_id")
    return Tables(games=games, tl=tl, team=team, elo=elo, injuries=injuries,
                  ir_players=ir_players)  # fmt: skip


def build_features(
    staged_games: pd.DataFrame,
    team_games: pd.DataFrame,
    player_games: pd.DataFrame,
    upcoming: pd.DataFrame | None = None,
    elo_params: EloParams | None = None,
    first_season: str = FIRST_SEASON,
    tables: Tables | None = None,
    injuries: pd.DataFrame | None = None,
    postseason: bool = False,
) -> pd.DataFrame:
    """One row per regular-season game (and with ``postseason``, per play-in and playoff game too:
    Phase 19). Postseason rows use the same features: the team timeline and Elo already run through
    every game, so a playoff game's form includes the earlier playoff games, and adding the rows
    leaves every regular-season value unchanged."""
    t = tables or build_tables(staged_games, team_games, player_games, upcoming, elo_params,
                               injuries)  # fmt: skip
    games, team, elo = t.games, t.team, t.elo

    in_window = games["season"].map(season_start_year) >= season_start_year(first_season)
    types = ("regular", *POSTSEASON_TYPES) if postseason else ("regular",)
    rows = games[games["season_type"].isin(types) & in_window]
    rows = rows.set_index("game_id")
    home = team.reindex(pd.MultiIndex.from_arrays([rows.index, rows["home_team_id"]]))
    away = team.reindex(pd.MultiIndex.from_arrays([rows.index, rows["away_team_id"]]))
    home.index = away.index = rows.index

    out = rows[[c for c in KEY_COLUMNS if c != "game_id"]].copy()
    out[TARGET] = rows["home_win"].astype("boolean")
    e = elo.reindex(rows.index)
    out["elo_diff"] = e["elo_home"] + e["elo_hfa"] - e["elo_away"]
    out["elo_prob_home"] = e["elo_prob_home"]
    out["elo_hfa"] = e["elo_hfa"]
    out["is_neutral_f"] = rows["is_neutral"].astype(float)
    # Postseason games count in games_played; progress stops at the end of the regular season.
    progress = (home["games_played"] + away["games_played"]) / 2 / 82
    out["season_progress"] = progress.clip(upper=1.0)
    out["home_venue_win_pct"] = home["venue_win_pct"]
    out["away_venue_win_pct"] = away["venue_win_pct"]
    for c in DIFF_SOURCES:
        out[f"diff_{c}"] = home[c] - away[c]
    for c in RAW_SOURCES:
        out[f"home_{c}"] = home[c]
        out[f"away_{c}"] = away[c]
    hp, ap = (rows[c].astype("Float64").to_numpy(dtype=float, na_value=np.nan)
              for c in ("home_pts", "away_pts"))  # fmt: skip
    out["home_margin"] = hp - ap
    out["total_pts"] = hp + ap
    out.loc[~rows["played"].astype(bool), SCORE_TARGETS] = float("nan")
    level = league_level(games, t.tl).reindex(rows["game_date"].to_numpy())
    for c in level.columns:
        out[c] = level[c].to_numpy()
    for c in SUM_SOURCES:
        out[f"sum_{c}"] = home[c] + away[c]
    out = out.reset_index()
    cols = [*FEATURE_COLUMNS, *SCORE_FEATURE_COLUMNS]
    out[cols] = out[cols].astype(float)
    return (
        out[[*KEY_COLUMNS, TARGET, *SCORE_TARGETS, *FEATURE_COLUMNS, *SCORE_FEATURE_COLUMNS]]
        .sort_values(["game_date", "game_id"])
        .reset_index(drop=True)
    )


def league_level(games: pd.DataFrame, tl: pd.DataFrame,
                 n: int = LEAGUE_LEVEL_GAMES) -> pd.DataFrame:  # fmt: skip
    """The league's scoring level going into each date: mean total points and pace over the last
    ``n`` regular-season games played on strictly earlier dates. Indexed by every game date."""
    reg = games[games["played"].astype(bool) & (games["season_type"] == "regular")]
    pace = tl[tl["played"]].groupby("game_id")["pace"].mean()
    played = pd.DataFrame({
        "game_date": reg["game_date"].to_numpy(),
        "total": (reg["home_pts"] + reg["away_pts"]).astype(float).to_numpy(),
        "pace": pace.reindex(reg["game_id"]).to_numpy(),
    }).sort_values("game_date", kind="stable")  # fmt: skip
    dates = pd.DatetimeIndex(sorted(games["game_date"].unique()))
    # Games before each date (strictly earlier), then the mean of the last n of them.
    k = np.searchsorted(played["game_date"].to_numpy(), dates.to_numpy(), side="left")
    out = {}
    for name, col in (("league_total_pts", "total"), ("league_pace", "pace")):
        v = played[col].to_numpy()
        ok = ~np.isnan(v)
        cs, cn = np.r_[0.0, np.cumsum(np.where(ok, v, 0.0))], np.r_[0, np.cumsum(ok)]
        lo = np.maximum(k - n, 0)
        cnt = cn[k] - cn[lo]
        with np.errstate(invalid="ignore", divide="ignore"):
            out[name] = np.where(cnt > 0, (cs[k] - cs[lo]) / cnt, np.nan)
    return pd.DataFrame(out, index=dates)


# Bump whenever a feature's definition changes (the hash must change with it).
# v1: stats.nba.com advanced ratings. v2: box-score possession formula for pace and ratings.
# v3: lineup strength (features/lineup.py). v4: the official injury report (features/injury.py).
# v5: projected-score targets and features (league scoring level, home-plus-away sums).
# v6: play-in and playoff rows in the saved table (Phase 19); regular-season rows unchanged.
FEATURES_VERSION = 6


def features_hash(df: pd.DataFrame, elo_params: EloParams) -> str:
    """Hash of the feature schema, Elo parameters and data window (stored with predictions)."""
    played = df[df["played"]]
    payload = {
        "version": FEATURES_VERSION,
        "columns": [[c, str(df[c].dtype)] for c in df.columns],
        "elo": elo_params.__dict__,
        "window": [str(played["game_date"].min().date()), str(played["game_date"].max().date())],
        "rows": len(played),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]


def build_and_save(
    staged_dir: Path = STAGED_DIR,
    out_dir: Path = FEATURES_DIR,
    upcoming: pd.DataFrame | None = None,
    snapshot: str = "am",
) -> tuple[pd.DataFrame, str]:
    from tipoff.ingest.injury_report import load_staged

    params = EloParams.load()
    df = build_features(
        pd.read_parquet(staged_dir / "games.parquet"),
        pd.read_parquet(staged_dir / "team_games.parquet"),
        pd.read_parquet(staged_dir / "player_games.parquet"),
        upcoming=upcoming,
        elo_params=params,
        injuries=load_staged(staged_dir, snapshot),
        postseason=True,
    )
    df = GameFeatures.validate(df, lazy=True)
    digest = features_hash(df, params)
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out_dir / "game_features.parquet", index=False)
    (out_dir / "game_features.meta.json").write_text(
        json.dumps(
            {
                "features_hash": digest,
                "feature_columns": FEATURE_COLUMNS,
                "elo_params": params.__dict__,
                "rows": len(df),
            },
            indent=2,
        )
    )
    return df, digest

"""Live player lines on game night (Phase 22): each projected player's line so far and projected
final, from the same play-by-play document the win probability reads, written to
``live_player_lines`` (one row per game). Only for games with published player projections."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Engine, MetaData, Table, text

from tipoff.db import tables, upsert
from tipoff.ingest.pbp import clock_seconds, elapsed
from tipoff.ingest.pbp_players import lines_at, parse_events
from tipoff.models.live_players import REGULATION, STATS


def published_projections(engine: Engine, game_ids: list[str]) -> dict[str, pd.DataFrame]:
    """Each game's published pregame projections (the current set): player_id, team_id,
    proj_minutes, proj_pts, proj_reb, proj_ast."""
    if not game_ids:
        return {}
    with engine.connect() as conn:
        df = pd.read_sql(text("""
            select game_id, player_id, team_id, proj_minutes, pts as proj_pts, reb as proj_reb,
                   ast as proj_ast
            from current_player_projections where game_id = any(:ids)
        """), conn, params={"ids": list(game_ids)})  # fmt: skip
    return {gid: g.reset_index(drop=True) for gid, g in df.groupby("game_id")}


def game_state(doc: dict[str, Any]) -> dict[str, float]:
    """The latest moment in the document: elapsed seconds, period, clock, home and away score."""
    acts = doc["game"]["actions"]
    if not acts:
        return {"elapsed": 0.0, "period": 1, "clock": 720.0, "home_score": 0, "away_score": 0}
    a = max(acts, key=lambda x: x["orderNumber"])
    hs = max(int(x.get("scoreHome") or 0) for x in acts)
    aw = max(int(x.get("scoreAway") or 0) for x in acts)
    period, clock = int(a["period"]), clock_seconds(a.get("clock"))
    return {"elapsed": elapsed(period, clock), "period": period, "clock": clock,
            "home_score": hs, "away_score": aw}  # fmt: skip


def player_rows(doc: dict[str, Any], proj: pd.DataFrame, home_team_id: int) -> pd.DataFrame:
    """The model's input rows for the projected players at the document's latest moment."""
    st = game_state(doc)
    ev = parse_events(doc)
    now = lines_at(ev, np.array([st["elapsed"] + 0.5]))
    df = proj.merge(now.drop(columns=["team_id"]), on="player_id", how="left")
    for c in ("pts", "reb", "ast", "pf", "minutes"):
        df[c] = df[c].fillna(0.0)
    df["on_floor"] = df["on_floor"].fillna(False).astype(bool)
    t = st["elapsed"]
    df["elapsed"] = t
    df["overtime"] = float(t >= REGULATION)
    df["seconds_left"] = st["clock"] if t >= REGULATION else max(REGULATION - t, 0.0)
    home_margin = st["home_score"] - st["away_score"]
    df["margin"] = np.where(df["team_id"] == home_team_id, home_margin, -home_margin)
    return df


def lines(doc: dict[str, Any], proj: pd.DataFrame, home_team_id: int, model,
          final: bool = False) -> dict:  # fmt: skip
    """The ``live_player_lines`` values for a game. When ``final``, the projection is the line."""
    st = game_state(doc)
    rows = player_rows(doc, proj, home_team_id)
    pred = None if final else model.predict(rows)
    players = []
    for i, r in rows.iterrows():
        p: dict[str, Any] = {"playerId": int(r["player_id"]), "teamId": int(r["team_id"]),
                             "minutes": round(float(r["minutes"]), 1), "pf": int(r["pf"]),
                             "onFloor": bool(r["on_floor"])}  # fmt: skip
        for s in STATS:
            cap = s.capitalize()
            now = float(r[s])
            p[s] = int(now)
            if final:
                p[f"proj{cap}"] = p[f"proj{cap}Lo"] = p[f"proj{cap}Hi"] = now
            else:
                p[f"proj{cap}"] = round(float(pred.loc[i, s]), 1)
                p[f"proj{cap}Lo"] = round(float(pred.loc[i, f"{s}_lo"]), 1)
                p[f"proj{cap}Hi"] = round(float(pred.loc[i, f"{s}_hi"]), 1)
        players.append(p)
    return {"period": int(st["period"]), "clock": float(st["clock"]), "is_final": final,
            "players": players}  # fmt: skip


def write_lines(engine: Engine, rows: dict[str, dict], model, now: datetime | None = None) -> int:
    if not rows:
        return 0
    now = now or datetime.now(UTC)
    t = tables(engine)
    upsert(engine, t["model_versions"], [{
        "model_version": model.version, "kind": "live-player",
        "trained_at": getattr(model, "trained_at", now),
        "train_window": getattr(model, "train_window", None), "metrics": None,
        "mlflow_run_id": getattr(model, "mlflow_run_id", None)}], ["model_version"],
        update=["trained_at", "train_window", "mlflow_run_id"])  # fmt: skip
    lp = Table("live_player_lines", MetaData(), autoload_with=engine)
    out = [{"game_id": gid, "model_version": model.version, "updated_at": now, **v}
           for gid, v in rows.items()]  # fmt: skip
    return upsert(engine, lp, out, ["game_id"],
                  update=["model_version", "updated_at", "period", "clock", "is_final",
                          "players"])  # fmt: skip

"""cdn.nba.com play-by-play -> one staged row per game state (safe to run in CI).

cdn.nba.com has play-by-play from 2019-20 on (earlier games answer 403). Raw documents are cached
gzipped under ``data/raw/cdn/pbp/{season}/{game_id}.json.gz`` and never re-fetched; games that
answer 403 are listed in ``missing.json`` so they aren't asked for again. Staged rows go to
``data/staged/pbp/{season}.parquet``: one row per change of score, clock, period or possession,
in play order, from the home team's side.
"""

from __future__ import annotations

import gzip
import json
import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from tipoff.config import RAW_CDN_DIR, STAGED_DIR
from tipoff.ingest.http import PermanentHTTPError, TransientHTTPError, get_cdn_json

log = logging.getLogger(__name__)

PBP_URL = "https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_{game_id}.json"
PBP_RAW_DIR = RAW_CDN_DIR / "pbp"
PBP_STAGED_DIR = STAGED_DIR / "pbp"
FIRST_PBP_SEASON = "2019-20"
PBP_PREFIXES = ("002", "004", "005")
REGULATION_PERIOD = 720.0  # seconds
OVERTIME_PERIOD = 300.0
REGULATION = 4 * REGULATION_PERIOD
_CLOCK = re.compile(r"PT(?:(\d+)M)?(?:([\d.]+)S)?")

COLUMNS = ["game_id", "order", "period", "clock", "seconds_left", "elapsed",
           "home_score", "away_score", "possession", "action_type"]  # fmt: skip


def clock_seconds(value: str | None) -> float:
    """'PT11M43.00S' -> 703.0 seconds left in the period."""
    if not value:
        return 0.0
    m = _CLOCK.fullmatch(value)
    if not m:
        raise ValueError(f"Unexpected clock format: {value!r}")
    return int(m.group(1) or 0) * 60 + float(m.group(2) or 0)


def period_length(period: int) -> float:
    return REGULATION_PERIOD if period <= 4 else OVERTIME_PERIOD


def time_left(period: int, clock: float) -> float:
    """Seconds left in the game as it stands: regulation counts down from 2,880; in overtime,
    what's left of the overtime period (the game ends then unless it's tied)."""
    return clock + (4 - period) * REGULATION_PERIOD if period <= 4 else clock


def elapsed(period: int, clock: float) -> float:
    """Seconds played since tip-off, overtime included."""
    before = min(period - 1, 4) * REGULATION_PERIOD + max(period - 5, 0) * OVERTIME_PERIOD
    return before + period_length(period) - clock


def parse_pbp(doc: dict[str, Any], home_team_id: int, away_team_id: int) -> pd.DataFrame:
    """Game states in play order. ``possession`` is +1 when the home team has the ball, -1 away,
    0 unknown (between periods, jump balls). Rows where nothing in the state changed are dropped,
    but the first and last plays are always kept."""
    game_id = doc["game"]["gameId"]
    rows = []
    for a in sorted(doc["game"]["actions"], key=lambda a: a["orderNumber"]):
        period = int(a["period"])
        clock = clock_seconds(a.get("clock"))
        team = int(a.get("possession") or 0)
        rows.append({
            "game_id": game_id, "order": int(a["orderNumber"]), "period": period,
            "clock": clock, "seconds_left": time_left(period, clock),
            "elapsed": elapsed(period, clock),
            "home_score": int(a.get("scoreHome") or 0), "away_score": int(a.get("scoreAway") or 0),
            "possession": 1 if team == home_team_id else -1 if team == away_team_id else 0,
            "action_type": str(a.get("actionType") or ""),
        })  # fmt: skip
    df = pd.DataFrame(rows, columns=COLUMNS)
    if df.empty:
        return df
    # Scores in the feed can lag a play (the score on a free throw's row): carry the max forward.
    df["home_score"] = df["home_score"].cummax()
    df["away_score"] = df["away_score"].cummax()
    state = df[["period", "clock", "home_score", "away_score", "possession"]]
    changed = (state != state.shift()).any(axis=1).to_numpy().copy()
    changed[0] = changed[-1] = True
    return df[changed].reset_index(drop=True)


class PbpCache:
    """Raw documents on disk, gzipped, one per game; 403s remembered in ``missing.json``."""

    def __init__(self, root: Path = PBP_RAW_DIR) -> None:
        self.root = root
        self._missing_path = root / "missing.json"
        path = self._missing_path
        self.missing: set[str] = set(json.loads(path.read_text())) if path.exists() else set()

    def path(self, season: str, game_id: str) -> Path:
        return self.root / season / f"{game_id}.json.gz"

    def get(self, season: str, game_id: str, fetch: Callable[[str], dict] = get_cdn_json):
        """The cached document, or fetched and cached; None if cdn.nba.com doesn't have it."""
        path = self.path(season, game_id)
        if path.exists():
            return json.loads(gzip.decompress(path.read_bytes()))
        if game_id in self.missing:
            return None
        try:
            doc = fetch(PBP_URL.format(game_id=game_id))
        except PermanentHTTPError:
            self.missing.add(game_id)
            self._missing_path.parent.mkdir(parents=True, exist_ok=True)
            self._missing_path.write_text(json.dumps(sorted(self.missing)))
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(json.dumps(doc).encode()))
        return doc


def pbp_games(games: pd.DataFrame, first_season: str = FIRST_PBP_SEASON) -> pd.DataFrame:
    """Finished regular, play-in and playoff games from ``first_season`` on (staged games)."""
    keep = (games["season"] >= first_season) & games["game_id"].str[:3].isin(PBP_PREFIXES)
    return games[keep & games["home_pts"].notna()].sort_values(["game_date", "game_id"])


def stage_pbp(
    games: pd.DataFrame,
    cache: PbpCache | None = None,
    out_dir: Path = PBP_STAGED_DIR,
    fetch: Callable[[str], dict] = get_cdn_json,
    progress: bool = False,
) -> dict[str, int]:
    """Stage play-by-play for ``games`` (staged game rows), skipping games already staged.
    A game whose last score doesn't match the box score is left out and logged."""
    cache = cache or PbpCache()
    counts = {"staged": 0, "missing": 0, "mismatch": 0, "failed": 0, "already": 0}
    for season, season_games in games.groupby("season", sort=True):
        path = out_dir / f"{season}.parquet"
        old = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=COLUMNS)
        done = set(old["game_id"])
        frames = []
        todo = season_games[~season_games["game_id"].isin(done)]
        counts["already"] += len(season_games) - len(todo)
        for i, g in enumerate(todo.itertuples(index=False)):
            try:
                doc = cache.get(season, g.game_id, fetch)
            except TransientHTTPError as e:  # broken after retries: try again on the next run
                log.warning("pbp %s: %s; skipped for now", g.game_id, e)
                counts["failed"] += 1
                continue
            if doc is None:
                counts["missing"] += 1
                continue
            df = parse_pbp(doc, int(g.home_team_id), int(g.away_team_id))
            last = df.iloc[-1] if len(df) else None
            if last is None or (last.home_score, last.away_score) != (g.home_pts, g.away_pts):
                log.warning("pbp %s: final score doesn't match the box score; skipped", g.game_id)
                counts["mismatch"] += 1
                continue
            frames.append(df)
            counts["staged"] += 1
            if progress and (i + 1) % 100 == 0:
                print(f"pbp {season}: {i + 1}/{len(todo)}", flush=True)
        if frames:
            new = pd.concat([old, *frames], ignore_index=True) if len(old) else pd.concat(frames)
            path.parent.mkdir(parents=True, exist_ok=True)
            new.astype({"order": np.int64, "period": np.int16, "home_score": np.int16,
                        "away_score": np.int16, "possession": np.int8}).to_parquet(
                path, index=False)  # fmt: skip
    return counts


def load_pbp(seasons: list[str] | None = None, root: Path = PBP_STAGED_DIR) -> pd.DataFrame:
    """Staged play-by-play for ``seasons`` (all staged seasons if None)."""
    paths = sorted(root.glob("*.parquet"))
    if seasons is not None:
        paths = [p for p in paths if p.stem in set(seasons)]
    if not paths:
        return pd.DataFrame(columns=COLUMNS)
    return pd.concat([pd.read_parquet(p).assign(season=p.stem) for p in paths], ignore_index=True)

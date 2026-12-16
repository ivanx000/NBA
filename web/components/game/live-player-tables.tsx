"use client";

import { useEffect, useMemo, useState } from "react";

import type { PlayerAdvanced } from "@/lib/advanced-stats";
import { liveByPlayer, type LivePlayerLines } from "@/lib/live-lines";
import type { GamePlayers } from "@/lib/players";
import { POLL_MS } from "@/lib/win-prob";

import { PlayerTable } from "./player-lines";

type Side = { key: "away" | "home"; teamName: string; color: string };

/**
 * The game page's player tables while the game is on: each projected player's line so far and his
 * projected final, refreshed about every 30 seconds while the tab is visible. Before the first
 * live update (or with no live model), the pregame projections.
 */
export function LivePlayerTables({
  gameId,
  players,
  sides,
  initial,
  advanced,
}: {
  gameId: string;
  players: GamePlayers;
  sides: Side[];
  initial: LivePlayerLines | null;
  advanced?: Record<number, PlayerAdvanced>;
}) {
  const [data, setData] = useState(initial);
  const done = data?.isFinal ?? false;
  useEffect(() => {
    if (done) return;
    let stopped = false;
    const load = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const res = await fetch(`/api/live-player-lines/${gameId}`, { cache: "no-store" });
        if (res.ok && !stopped) setData((await res.json()) as LivePlayerLines);
      } catch {
        // A missed update is fine: the next one comes in 30 seconds.
      }
    };
    void load();
    const timer = window.setInterval(load, POLL_MS);
    document.addEventListener("visibilitychange", load);
    return () => {
      stopped = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
    };
  }, [gameId, done]);

  const all = useMemo(() => [...players.home, ...players.away], [players]);
  const live = useMemo(() => (data ? liveByPlayer(data, all) : undefined), [data, all]);
  return (
    <div className="player-tables" aria-live="off">
      {sides.map((s) =>
        players[s.key].length ? (
          <PlayerTable
            key={s.key}
            lines={players[s.key]}
            teamName={s.teamName}
            color={s.color}
            advanced={advanced}
            live={live}
          />
        ) : null,
      )}
    </div>
  );
}

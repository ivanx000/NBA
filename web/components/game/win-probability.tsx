"use client";

import { type PointerEvent, useEffect, useId, useMemo, useState } from "react";

import {
  chartPath,
  clockLabel,
  gameLength,
  leadSwings,
  momentLabel,
  periodMarks,
  POLL_MS,
  type WinProbability,
  type WinProbPoint,
  winnersLow,
} from "@/lib/win-prob";

import "./win-probability.css";

const W = 640;
const H = 220;

type Side = { abbr: string; name: string; color: string };

function pct(p: number): string {
  return `${Math.round(p * 100)}%`;
}

/** Ask for fresh numbers about every 30 seconds while the game is on and the tab is visible. */
function useLiveChart(gameId: string, initial: WinProbability | null, live: boolean) {
  const [data, setData] = useState(initial);
  const done = data?.isFinal ?? false;
  useEffect(() => {
    if (!live || done) return;
    let stopped = false;
    const load = async () => {
      if (document.visibilityState !== "visible") return;
      try {
        const res = await fetch(`/api/win-probability/${gameId}`, { cache: "no-store" });
        if (res.ok && !stopped) setData((await res.json()) as WinProbability);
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
  }, [gameId, live, done]);
  return data;
}

function Summary({ data, home, away }: { data: WinProbability; home: Side; away: Side }) {
  if (!data.isFinal) {
    const homeAhead = data.homeWinProb >= 0.5;
    const leader = homeAhead ? home : away;
    return (
      <p className="winprob__now">
        <b style={{ color: leader.color }}>
          {leader.abbr} {pct(homeAhead ? data.homeWinProb : 1 - data.homeWinProb)}
        </b>
        <span className="winprob__clock tabular">
          {clockLabel(data)} · {away.abbr} {data.awayScore}–{data.homeScore} {home.abbr}
        </span>
      </p>
    );
  }
  const low = winnersLow(data);
  const winner = data.homeScore > data.awayScore ? home : away;
  const swings = leadSwings(data.points);
  return (
    <p className="winprob__note">
      {!low
        ? `The ${winner.name} were favored the whole game.`
        : low.elapsed === 0
          ? `The ${winner.name} won as the underdog: ${pct(low.prob)} at tip-off, their lowest of the game.`
          : `The ${winner.name} won after their chance fell to ${pct(low.prob)} (${momentLabel(low.elapsed)}).`}
      {swings > 0 && ` The favorite changed ${swings === 1 ? "once" : `${swings} times`}.`}
    </p>
  );
}

function Chart({
  points,
  period,
  final,
  home,
  away,
}: {
  points: WinProbPoint[];
  period: number;
  final: boolean;
  home: Side;
  away: Side;
}) {
  const id = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const length = gameLength(points, period);
  const path = useMemo(() => chartPath(points, length, W, H), [points, length]);
  const marks = periodMarks(length);
  const shown = points[hover ?? points.length - 1];

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const t = ((e.clientX - box.left) / box.width) * length;
    let best = 0;
    for (let i = 0; i < points.length && points[i][0] <= t; i += 1) best = i;
    setHover(best);
  };

  return (
    <figure className="winprob__figure">
      <svg
        className="winprob__chart"
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        role="img"
        aria-label={`Win probability through the game: ${home.abbr} at the top, ${away.abbr} at the bottom.`}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        <defs>
          <clipPath id={`${id}-top`}>
            <rect x={0} y={0} width={W} height={H / 2} />
          </clipPath>
          <clipPath id={`${id}-bottom`}>
            <rect x={0} y={H / 2} width={W} height={H / 2} />
          </clipPath>
        </defs>
        {marks.map((m, i) => (
          <g key={m.label}>
            {i > 0 && <line className="winprob__grid" x1={(m.start / length) * W} x2={(m.start / length) * W} y1={0} y2={H} />}
          </g>
        ))}
        <line className="winprob__even" x1={0} x2={W} y1={H / 2} y2={H / 2} />
        <path className="winprob__line" d={path} pathLength={1} stroke={home.color} clipPath={`url(#${id}-top)`} />
        <path className="winprob__line" d={path} pathLength={1} stroke={away.color} clipPath={`url(#${id}-bottom)`} />
        {hover !== null && shown && (
          <line className="winprob__rule" x1={(shown[0] / length) * W} x2={(shown[0] / length) * W} y1={0} y2={H} />
        )}
      </svg>
      <div className="winprob__axis tabular" aria-hidden>
        {marks.map((m) => (
          <span key={m.label} style={{ left: `${(((m.start + m.end) / 2) / length) * 100}%` }}>
            {m.label}
          </span>
        ))}
      </div>
      <span className="winprob__side winprob__side--top" style={{ color: home.color }} aria-hidden>
        {home.abbr}
      </span>
      <span className="winprob__side winprob__side--bottom" style={{ color: away.color }} aria-hidden>
        {away.abbr}
      </span>
      {shown && (
        <figcaption className="winprob__readout tabular">
          {hover !== null || shown[0] === 0 ? momentLabel(shown[0]) : final ? "Final" : "Latest"}
          {" · "}
          {away.abbr} {shown[3]}–{shown[2]} {home.abbr}
          {" · "}
          {shown[1] >= 0.5 ? `${home.abbr} ${pct(shown[1])}` : `${away.abbr} ${pct(1 - shown[1])}`}
        </figcaption>
      )}
    </figure>
  );
}

/**
 * The win-probability chart (Phase 20): the chance from tip-off (the pregame pick) to the end,
 * home team at the top. While the game is on it refreshes about every 30 seconds.
 */
export function WinProbabilityChart({
  gameId,
  initial,
  live,
  home,
  away,
}: {
  gameId: string;
  initial: WinProbability | null;
  live: boolean;
  home: Side;
  away: Side;
}) {
  const data = useLiveChart(gameId, initial, live);
  if (!data) {
    return <p className="breakdown__muted">The live chance appears within a minute or two of tip-off.</p>;
  }
  return (
    <div className="winprob">
      <Summary data={data} home={home} away={away} />
      <Chart points={data.points} period={data.period} final={data.isFinal} home={home} away={away} />
      <p className="breakdown__muted breakdown__small">
        Starts at the pregame pick ({home.abbr} {pct(data.pregameProb)}) and moves with the score, the time left and who
        has the ball.
        {data.source === "backfill"
          ? " Drawn after the game from its play-by-play, by a model that didn't train on this season."
          : data.isFinal
            ? ""
            : " Updates about every 30 seconds."}
      </p>
    </div>
  );
}

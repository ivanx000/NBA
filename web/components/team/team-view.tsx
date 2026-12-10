"use client";

import Link from "next/link";
import { type CSSProperties, useMemo } from "react";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { OddsTrendPlot, SeedStrip } from "@/components/odds/odds-view";
import { useReducedMotion } from "@/hooks/use-reduced-motion";
import { ordinal, showStat, TEAM_STATS } from "@/lib/advanced-stats";
import { shortDate, tipoffET } from "@/lib/dates";
import { fmtProb, likeliestSeed, projectedRecord } from "@/lib/odds";
import { sideScoreText } from "@/lib/score";
import {
  fmtRatingChange,
  modelRecord,
  pickRight,
  playedGames,
  ratingSummary,
  type TeamGame,
  type TeamPageData,
  teamPath,
  upcomingGames,
  won,
} from "@/lib/team-page";
import { requireTeam } from "@/lib/teams";

import "@/components/odds/odds.css";
import "./team.css";

const MUTED = "rgba(243, 246, 252, 0.55)";
const GRID = "rgba(243, 246, 252, 0.08)";
const pct = (p: number, digits = 0) => `${(p * 100).toFixed(digits)}%`;

function Opponent({ g }: { g: TeamGame }) {
  const opp = requireTeam(g.opponentId);
  return (
    <>
      <span className="team-muted">{g.atHome ? "vs" : "@"}</span>{" "}
      <Link href={teamPath(opp.abbr)} className="team-link">
        {opp.abbr}
      </Link>
      {g.stage && <span className="team-stage">{g.stage}</span>}
    </>
  );
}

function Stat({ label, value, note }: { label: string; value: string; note?: string }) {
  return (
    <div className="team-stat">
      <dt>{label}</dt>
      <dd className="tabular team-stat__value">{value}</dd>
      {note && <dd className="team-stat__note">{note}</dd>}
    </div>
  );
}

function RatingChart({ data, color, name }: { data: TeamPageData; color: string; name: string }) {
  const reduced = useReducedMotion();
  const summary = ratingSummary(data.ratings);
  // Round ticks (every 25 or 50 points) around the ratings and the 1500 line.
  const axis = useMemo(() => {
    const values = data.ratings.map((r) => r.rating).concat(1500);
    const span = Math.max(...values) - Math.min(...values);
    const step = span > 150 ? 50 : 25;
    const lo = Math.floor((Math.min(...values) - 10) / step) * step;
    const hi = Math.ceil((Math.max(...values) + 10) / step) * step;
    const ticks = Array.from({ length: (hi - lo) / step + 1 }, (_, i) => lo + i * step);
    return { domain: [lo, hi], ticks };
  }, [data.ratings]);
  if (!summary) return <p className="team-muted">The first ratings arrive with the season&apos;s first simulation.</p>;
  return (
    <>
      <p className="team-muted team-small">
        Elo rating going into each day; 1500 is the league average. {name} are {ordinal(summary.rank)} of 30 now, between{" "}
        {ordinal(summary.bestRank)} and {ordinal(summary.worstRank)} since {shortDate(summary.from)}.
      </p>
      <div
        className="team-plot"
        role="img"
        aria-label={`${name}: Elo rating ${Math.round(summary.rating)}, ${ordinal(summary.rank)} in the league, ${fmtRatingChange(summary.change)} since ${shortDate(summary.from)}.`}
      >
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data.ratings} margin={{ top: 10, right: 12, bottom: 0, left: -6 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="asOf" tickFormatter={shortDate} tick={{ fill: MUTED, fontSize: 11 }} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={32} />
            <YAxis domain={axis.domain} ticks={axis.ticks} tickFormatter={(v) => String(Math.round(Number(v)))} tick={{ fill: MUTED, fontSize: 11 }} tickLine={false} axisLine={false} />
            <ReferenceLine y={1500} stroke={MUTED} strokeDasharray="2 4" label={{ value: "League average", fill: MUTED, fontSize: 10, position: "insideBottomRight" }} />
            <Tooltip
              contentStyle={{ background: "#0a1022", border: "1px solid rgba(243,246,252,0.14)", borderRadius: 8 }}
              labelFormatter={(d) => shortDate(String(d))}
              formatter={(v, _name, item) => [`${Math.round(Number(v))} · ${ordinal((item.payload as { rank: number }).rank)}`, "Elo"]}
            />
            <Line type="monotone" dataKey="rating" stroke={color} dot={false} strokeWidth={2.2} isAnimationActive={!reduced} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

function SeasonOdds({ data, name }: { data: TeamPageData; name: string }) {
  const o = data.odds;
  if (!o) return <p className="team-muted">The season simulation hasn&apos;t run yet. Check back tomorrow morning.</p>;
  const seed = likeliestSeed(o);
  return (
    <>
      <p className="team-lede">
        Projected <b className="tabular">{projectedRecord(o)}</b>{" "}
        <span className="team-muted">
          (80% range {Math.round(o.winsP10)}–{Math.round(o.winsP90)} wins)
        </span>
        , most likely the {ordinal(seed)} seed in the {o.conference}.
      </p>
      <p className="team-seeds">
        <span className="team-muted team-small">Seed 1 → 15</span> <SeedStrip team={o} />
      </p>
      <dl className="team-stats">
        <Stat label="Top six" value={fmtProb(o.top6Prob)} />
        <Stat label="Play-in" value={fmtProb(o.playinProb)} />
        <Stat label="Playoffs" value={fmtProb(o.playoffProb)} />
        <Stat label="Conf. finals" value={fmtProb(o.confFinalsProb)} />
        <Stat label="Finals" value={fmtProb(o.finalsProb)} />
        <Stat label="Title" value={fmtProb(o.titleProb)} />
      </dl>
      <h3 className="team-h3">Over the season</h3>
      <OddsTrendPlot data={data.oddsHistory} label={name} />
      <p className="team-muted team-small">
        As of {shortDate(data.asOf!)}, from 10,000 simulated seasons. <Link href="/odds">Every team</Link> ·{" "}
        <Link href="/docs/season-odds">How it works</Link>
      </p>
    </>
  );
}

function ModelOnTeam({ data, name }: { data: TeamPageData; name: string }) {
  const record = modelRecord(data.games);
  const played = playedGames(data.games);
  return (
    <>
      {record.n ? (
        <dl className="team-stats">
          <Stat
            label="Model's picks"
            value={`${record.right}–${record.n - record.right}`}
            note={`${pct(record.model.accuracy)} right · Elo ${record.elo.n ? pct(record.elo.accuracy) : "—"}`}
          />
          <Stat
            label="Log loss"
            value={record.model.logLoss.toFixed(3)}
            note={`Elo ${record.elo.n ? record.elo.logLoss.toFixed(3) : "—"} · lower is better`}
          />
        </dl>
      ) : (
        <p className="team-muted">No graded games yet.</p>
      )}
      <div className="team-table">
        <table>
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Opponent</th>
              <th scope="col">Result</th>
              <th scope="col" className="team-wide">
                Projected
              </th>
              <th scope="col">Model</th>
              <th scope="col" className="team-wide">
                Elo
              </th>
              <th scope="col" className="team-wide">
                <span className="sr-only">Breakdown</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {played.map((g) => {
              const right = pickRight(g);
              const eloRight = g.eloWinProb === null ? null : g.eloWinProb >= 0.5 === won(g);
              const favored = g.winProb === null ? null : g.winProb >= 0.5;
              return (
                <tr key={g.gameId} data-correct={right ?? undefined}>
                  <td className="tabular">
                    <Link href={`/game/${g.gameId}`} className="team-date">
                      {shortDate(g.gameDate)}
                    </Link>
                  </td>
                  <td>
                    <Opponent g={g} />
                  </td>
                  <td className="tabular">
                    <span className="team-wl" data-won={won(g)}>
                      {won(g) ? "W" : "L"}
                    </span>{" "}
                    {g.pointsFor}–{g.pointsAgainst}
                  </td>
                  <td className="tabular team-muted team-wide">{g.score ? sideScoreText(g.score, g.atHome) : "—"}</td>
                  <td className="tabular">
                    {g.winProb === null ? (
                      <span className="team-muted">—</span>
                    ) : (
                      <>
                        <span className="team-mark" aria-label={right ? "right" : "missed"}>
                          {right ? "✓" : "✗"}
                        </span>{" "}
                        {favored ? data.team.abbr : requireTeam(g.opponentId).abbr} {pct(favored ? g.winProb : 1 - g.winProb)}
                      </>
                    )}
                  </td>
                  <td className="tabular team-muted team-wide">{eloRight === null ? "—" : eloRight ? "✓" : "✗"}</td>
                  <td className="team-wide">
                    <Link href={`/game/${g.gameId}`} className="team-link team-small" aria-label={`Breakdown: ${shortDate(g.gameDate)}`}>
                      Breakdown
                    </Link>
                  </td>
                </tr>
              );
            })}
            {played.length === 0 && (
              <tr>
                <td colSpan={7} className="team-muted">
                  {name} haven&apos;t played yet this season.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <p className="team-muted team-small">
        Pregame picks only. The record above counts regular-season games, like <Link href="/performance">the report
        card</Link>; play-in and playoff picks are graded in its Playoffs view. Games before the model went live are
        walk-forward backtests.
      </p>
    </>
  );
}

function ComingUp({ data }: { data: TeamPageData }) {
  const next = upcomingGames(data.games);
  if (!next.length) return <p className="team-muted">No games scheduled.</p>;
  return (
    <ul className="team-next">
      {next.map((g) => (
        <li key={g.gameId}>
          <Link href={`/game/${g.gameId}`}>
            <span className="tabular team-muted">{shortDate(g.gameDate)}</span>
            <span>
              {g.atHome ? "vs" : "@"} {requireTeam(g.opponentId).name}
              {g.stage && <span className="team-stage">{g.stage}</span>}
            </span>
            <span className="tabular team-muted">{tipoffET(g.tipoffUtc) ?? "Time TBD"}</span>
            <span className="tabular team-muted team-wide team-next__score">
              {g.score ? `Proj. ${sideScoreText(g.score, g.atHome)}` : ""}
            </span>
            <span className="tabular team-next__prob">
              {g.winProb === null ? <span className="team-muted">Pick on game day</span> : `${pct(g.winProb)} to win`}
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Advanced({ data }: { data: TeamPageData }) {
  const a = data.advanced;
  const avg = data.leagueAverage;
  if (!a || !avg) return <p className="team-muted">Not enough games yet this season.</p>;
  return (
    <div className="team-table">
      <table>
        <thead>
          <tr>
            <th scope="col">Stat</th>
            <th scope="col" className="team-num">
              {data.team.abbr}
            </th>
            <th scope="col" className="team-num">
              Rank
            </th>
            <th scope="col" className="team-num">
              League avg
            </th>
          </tr>
        </thead>
        <tbody>
          {TEAM_STATS.map((def) => {
            const rank = a.ranks[def.key];
            const tier = def.key === "pace" ? undefined : rank <= 10 ? "top" : rank > a.of - 10 ? "bottom" : undefined;
            return (
              <tr key={def.key} title={def.note}>
                <td>{def.label}</td>
                <td className="tabular team-num team-strong">{showStat(def.key, a.values[def.key], def.kind)}</td>
                <td className="tabular team-num" data-tier={tier}>
                  {ordinal(rank)}
                </td>
                <td className="tabular team-num team-muted">{showStat(def.key, avg[def.key], def.kind)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="team-muted team-small">
        Season to date, {a.games} games. Ranks out of {a.of}; pace has no better side (1st = fastest).
      </p>
    </div>
  );
}

/** /teams/[abbr]: one team's season. */
export function TeamView({ data, color }: { data: TeamPageData; color: string }) {
  const { team } = data;
  const summary = ratingSummary(data.ratings);
  const regular = playedGames(data.games).filter((g) => g.seasonType === "regular");
  const wins = regular.filter(won).length;
  return (
    <div className="team" style={{ "--team": color } as CSSProperties}>
      <dl className="team-stats team-stats--head">
        <Stat label="Record" value={`${wins}–${regular.length - wins}`} note="Regular season" />
        <Stat
          label="Elo rating"
          value={summary ? String(Math.round(summary.rating)) : "—"}
          note={summary ? `${ordinal(summary.rank)} of 30 · ${fmtRatingChange(summary.change)} since ${shortDate(summary.from)}` : undefined}
        />
        <Stat label="Playoffs" value={data.odds ? fmtProb(data.odds.playoffProb) : "—"} note="Chance, simulated" />
        <Stat label="Title" value={data.odds ? fmtProb(data.odds.titleProb) : "—"} note="Chance, simulated" />
      </dl>

      <section className="team-section" aria-labelledby="rating">
        <h2 id="rating" className="eyebrow">
          Rating over time
        </h2>
        <RatingChart data={data} color={color} name={team.name} />
      </section>

      <section className="team-section" aria-labelledby="odds">
        <h2 id="odds" className="eyebrow">
          Season odds
        </h2>
        <SeasonOdds data={data} name={team.name} />
      </section>

      <section className="team-section" aria-labelledby="next">
        <h2 id="next" className="eyebrow">
          Coming up
        </h2>
        <ComingUp data={data} />
      </section>

      <section className="team-section" aria-labelledby="picks">
        <h2 id="picks" className="eyebrow">
          The model on the {team.name}
        </h2>
        <ModelOnTeam data={data} name={team.name} />
      </section>

      <section className="team-section" aria-labelledby="advanced">
        <h2 id="advanced" className="eyebrow">
          Advanced stats
        </h2>
        <Advanced data={data} />
      </section>
    </div>
  );
}

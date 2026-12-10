"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { useReducedMotion } from "@/hooks/use-reduced-motion";
import { buildBracket } from "@/lib/bracket";
import { shortDate } from "@/lib/dates";
import {
  conferenceTable,
  fmtDelta,
  fmtProb,
  likeliestSeed,
  type OddsPoint,
  projectedRecord,
  type SeasonOddsReport,
  type TeamOdds,
  teamHistory,
} from "@/lib/odds";
import { readableTeamColor } from "@/lib/team-colors";
import { teamPath } from "@/lib/team-page";
import { type Conference, requireTeam } from "@/lib/teams";

import { BracketView } from "./bracket-view";
import "./odds.css";

const BLUE = "#5b8cff";
const MUTED = "rgba(243, 246, 252, 0.55)";
const GRID = "rgba(243, 246, 252, 0.08)";
const CONFERENCES: Conference[] = ["East", "West"];

function zone(i: number): "top6" | "playin" | "out" {
  return i < 6 ? "top6" : i < 10 ? "playin" : "out";
}

/** 15 cells, one per seed, shaded by how often the team finished there. */
export function SeedStrip({ team }: { team: TeamOdds }) {
  const seed = likeliestSeed(team);
  return (
    <span className="odds-seeds" role="img" aria-label={`Likeliest seed ${seed} (${fmtProb(team.seedProbs[seed - 1])})`}>
      {team.seedProbs.map((p, i) => (
        <span
          key={i}
          className="odds-seeds__cell"
          data-zone={zone(i)}
          style={{ opacity: p > 0 ? 0.12 + 0.88 * Math.sqrt(p) : 0.05 }}
          title={`Seed ${i + 1}: ${fmtProb(p)}`}
        />
      ))}
    </span>
  );
}

function ConferenceTable({
  conference,
  report,
  selected,
}: {
  conference: Conference;
  report: SeasonOddsReport;
  selected: number;
}) {
  const rows = conferenceTable(report.teams, conference);
  const before = report.weekAgo?.teams;
  return (
    <section className="odds-table" aria-labelledby={`conf-${conference}`}>
      <h2 id={`conf-${conference}`} className="eyebrow">
        {conference === "East" ? "Eastern" : "Western"} Conference
      </h2>
      <div className="odds-table__scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">
                <span className="sr-only">Projected place</span>
              </th>
              <th scope="col">Team</th>
              <th scope="col">Now</th>
              <th scope="col">Projected</th>
              <th scope="col" className="odds-wide">
                80% range
              </th>
              <th scope="col" className="odds-wide">
                Seed 1 → 15
              </th>
              <th scope="col" className="odds-num odds-mid">
                Play-in
              </th>
              <th scope="col" className="odds-num">
                Playoffs
              </th>
              <th scope="col" className="odds-num odds-wide">
                <abbr title={before ? `Change since ${shortDate(report.weekAgo!.asOf)}` : "Change over a week"}>Week</abbr>
              </th>
              <th scope="col" className="odds-num odds-wide">
                Conf. finals
              </th>
              <th scope="col" className="odds-num">
                Title
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t, i) => {
              const team = requireTeam(t.teamId);
              const delta = fmtDelta(t.playoffProb, before?.[t.teamId]?.playoffProb);
              return (
                <tr key={t.teamId} data-zone={zone(i)} data-selected={t.teamId === selected || undefined}>
                  <td className="tabular odds-muted">{i + 1}</td>
                  <td>
                    <Link href={teamPath(t.abbr)} className="odds-team">
                      <span className="odds-team__dot" style={{ background: readableTeamColor(team) }} aria-hidden />
                      <span className="odds-team__abbr">{t.abbr}</span>
                      <span className="odds-team__name">{t.name}</span>
                    </Link>
                  </td>
                  <td className="tabular odds-muted">
                    {t.winsNow}–{t.lossesNow}
                  </td>
                  <td className="tabular">{projectedRecord(t)}</td>
                  <td className="tabular odds-muted odds-wide">
                    {Math.round(t.winsP10)}–{Math.round(t.winsP90)} W
                  </td>
                  <td className="odds-wide">
                    <SeedStrip team={t} />
                  </td>
                  <td className="tabular odds-num odds-muted odds-mid">{fmtProb(t.playinProb)}</td>
                  <td className="tabular odds-num odds-strong">{fmtProb(t.playoffProb)}</td>
                  <td className="tabular odds-num odds-wide" data-dir={delta.startsWith("+") ? "up" : delta ? "down" : undefined}>
                    {delta}
                  </td>
                  <td className="tabular odds-num odds-wide">{fmtProb(t.confFinalsProb)}</td>
                  <td className="tabular odds-num">{fmtProb(t.titleProb)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** One team's playoff and title chances over the season, with its legend. */
export function OddsTrendPlot({ data, label }: { data: OddsPoint[]; label: string }) {
  const reduced = useReducedMotion();
  return (
    <>
      <div
        className="odds-trend__plot"
        role="img"
        aria-label={`${label}: playoff chance ${fmtProb(data.at(-1)?.playoffProb ?? 0)}, title chance ${fmtProb(data.at(-1)?.titleProb ?? 0)}.`}
      >
        <ResponsiveContainer width="100%" height={260}>
          <LineChart data={data} margin={{ top: 10, right: 12, bottom: 0, left: -12 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="asOf" tickFormatter={shortDate} tick={{ fill: MUTED, fontSize: 11 }} tickLine={false} axisLine={{ stroke: GRID }} minTickGap={32} />
            <YAxis
              domain={[0, 1]}
              ticks={[0, 0.25, 0.5, 0.75, 1]}
              tickFormatter={(v) => `${Math.round(Number(v) * 100)}%`}
              tick={{ fill: MUTED, fontSize: 11 }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              contentStyle={{ background: "#0a1022", border: "1px solid rgba(243,246,252,0.14)", borderRadius: 8 }}
              labelFormatter={(d) => shortDate(String(d))}
              formatter={(v, name) => [fmtProb(Number(v)), name === "playoffProb" ? "Playoffs" : "Title"]}
            />
            <Line type="monotone" dataKey="titleProb" stroke={MUTED} strokeDasharray="4 4" dot={false} strokeWidth={1.5} isAnimationActive={!reduced} />
            <Line type="monotone" dataKey="playoffProb" stroke={BLUE} dot={false} strokeWidth={2.2} isAnimationActive={!reduced} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="odds-legend">
        <span className="odds-legend__playoffs" /> Playoffs <span className="odds-legend__title" /> Title
      </p>
    </>
  );
}

function Trend({ report, teamId, select }: { report: SeasonOddsReport; teamId: number; select: (id: number) => void }) {
  const data = useMemo(() => teamHistory(report.history, teamId), [report.history, teamId]);
  const team = requireTeam(teamId);
  const sorted = useMemo(() => [...report.teams].sort((a, b) => a.abbr.localeCompare(b.abbr)), [report.teams]);
  return (
    <section className="odds-trend" aria-labelledby="trend">
      <div className="odds-trend__head">
        <h2 id="trend" className="eyebrow">
          Over the season
        </h2>
        <label className="odds-select">
          <span className="sr-only">Team</span>
          <select value={teamId} onChange={(e) => select(Number(e.target.value))}>
            {sorted.map((t) => (
              <option key={t.teamId} value={t.teamId}>
                {t.city} {t.name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="odds-muted odds-small">
        {team.city} {team.name}: the chance of making the playoffs and of winning the title, as each morning&apos;s simulation saw it.
      </p>
      <OddsTrendPlot data={data} label={team.name} />
    </section>
  );
}

/* /odds: both conferences' season odds and one team's trend. */
export function OddsView({ report }: { report: SeasonOddsReport }) {
  const favorite = useMemo(() => [...report.teams].sort((a, b) => b.titleProb - a.titleProb)[0], [report.teams]);
  const [selected, setSelected] = useState(favorite.teamId);
  const select = (teamId: number) => setSelected(teamId);
  const bracket = useMemo(() => buildBracket(report.postseason ?? []), [report.postseason]);
  return (
    <div className="odds">
      <p className="odds-headline">
        Title favorite: <b>{requireTeam(favorite.teamId).name}</b> <span className="tabular">{fmtProb(favorite.titleProb)}</span>
      </p>
      <p className="odds-muted odds-small">
        As of {shortDate(report.asOf)} · {report.nSims.toLocaleString("en-US")} simulated seasons · top six go straight to the
        playoffs, 7–10 play in. &ldquo;—&rdquo; means it happened in none of them. <Link href="/docs/season-odds">How it works</Link>
      </p>
      {bracket && <BracketView bracket={bracket} teams={report.teams} />}
      {CONFERENCES.map((c) => (
        <ConferenceTable key={c} conference={c} report={report} selected={selected} />
      ))}
      <Trend report={report} teamId={selected} select={select} />
    </div>
  );
}

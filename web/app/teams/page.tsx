import type { Metadata } from "next";
import Link from "next/link";
import { connection } from "next/server";
import { Suspense } from "react";

import { PerformanceSkeleton } from "@/components/skeleton";
import { getSeasonOdds } from "@/lib/db/queries";
import { fmtProb, type TeamOdds } from "@/lib/odds";
import { pageMeta } from "@/lib/site";
import { readableTeamColor } from "@/lib/team-colors";
import { teamPath } from "@/lib/team-page";
import { type Conference, teams } from "@/lib/teams";

import "@/components/team/team.css";

export const metadata: Metadata = pageMeta({
  title: "Teams · NBA Game Predictor",
  description:
    "All 30 NBA teams by conference, with each team's record, Elo rating and playoff chance. Open one for its season through the model.",
  path: "/teams",
});

const CONFERENCES: Conference[] = ["East", "West"];

function ConferenceList({ conference, odds }: { conference: Conference; odds: Map<number, TeamOdds & { rank: number }> }) {
  // Best rated first; teams without a simulation yet go alphabetically after.
  const list = teams
    .filter((t) => t.conference === conference)
    .sort((a, b) => (odds.get(a.team_id)?.rank ?? 99) - (odds.get(b.team_id)?.rank ?? 99) || a.name.localeCompare(b.name));
  return (
    <section aria-labelledby={`conf-${conference}`}>
      <h2 id={`conf-${conference}`} className="eyebrow">
        {conference === "East" ? "Eastern" : "Western"} Conference
      </h2>
      <ul className="teams-list">
        {list.map((t) => {
          const o = odds.get(t.team_id);
          return (
            <li key={t.team_id}>
              <Link href={teamPath(t.abbr)}>
                <span className="teams-list__dot" style={{ background: readableTeamColor(t) }} aria-hidden />
                <span className="teams-list__name">
                  <span className="team-muted">{t.city}</span> <b>{t.name}</b>
                </span>
                <span className="tabular team-muted teams-list__num">{o ? `${o.winsNow}–${o.lossesNow}` : ""}</span>
                <span className="tabular team-muted teams-list__num teams-list__rating" title={o ? `Elo, ${o.rank} of 30` : undefined}>
                  {o ? Math.round(o.rating) : ""}
                </span>
                <span className="tabular teams-list__num" title="Playoff chance">
                  {o ? fmtProb(o.playoffProb) : ""}
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

async function Lists() {
  // The odds land each morning; read at request time (the query itself is cached).
  await connection();
  const report = await getSeasonOdds();
  const ranked = [...(report?.teams ?? [])].sort((a, b) => b.rating - a.rating);
  const odds = new Map(ranked.map((t, i) => [t.teamId, { ...t, rank: i + 1 }]));
  return (
    <>
      <p className="team-muted team-small mt-6">
        {report
          ? "Best rated first. Columns: record, Elo rating, playoff chance (from this morning's 10,000 simulated seasons)."
          : "Ratings and odds arrive with the season's first simulation."}
      </p>
      <div className="teams-grid">
        {CONFERENCES.map((c) => (
          <ConferenceList key={c} conference={c} odds={odds} />
        ))}
      </div>
    </>
  );
}

/** /teams: every team, by conference, each linking to its page. */
export default function Page() {
  return (
    <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 pt-28 pb-20 sm:px-6">
      <p className="eyebrow">30 teams</p>
      <h1 className="mt-3 font-display text-5xl leading-[0.95] font-extrabold uppercase sm:text-7xl">Teams</h1>
      <p className="mt-5 max-w-2xl text-lg text-muted-foreground">
        Every team&apos;s season through the model: how its rating moved, its playoff and title chances, and how the
        model&apos;s picks on its games went.
      </p>
      <Suspense fallback={<PerformanceSkeleton />}>
        <Lists />
      </Suspense>
    </main>
  );
}

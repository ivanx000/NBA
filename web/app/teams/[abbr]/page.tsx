import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";

import { TeamSkeleton } from "@/components/skeleton";
import { TeamView } from "@/components/team/team-view";
import { todayET } from "@/lib/dates";
import { getTeamPage } from "@/lib/db/queries";
import { pageMeta } from "@/lib/site";
import { readableTeamColor } from "@/lib/team-colors";
import { teamForSlug, teamPath, teamSlug } from "@/lib/team-page";
import { type Team, teamFullName, teams } from "@/lib/teams";

/** All 30 teams, prerendered (the shell; the season streams in per request). */
export function generateStaticParams() {
  return teams.map((t) => ({ abbr: teamSlug(t.abbr) }));
}

export async function generateMetadata({ params }: PageProps<"/teams/[abbr]">): Promise<Metadata> {
  const { abbr } = await params;
  const team = teamForSlug(abbr);
  if (!team) return { title: "No such team · NBA Game Predictor" };
  const name = teamFullName(team);
  return pageMeta({
    title: `${name} · NBA Game Predictor`,
    description: `The ${name}' season through the model: their Elo rating over time, their playoff and title chances, every game with the model's pick, and their advanced stats.`,
    path: teamPath(team.abbr),
    image: {
      url: `${teamPath(team.abbr)}/opengraph-image`,
      width: 1200,
      height: 630,
      alt: `${name}: rating and season odds`,
    },
  });
}

async function Season({ team }: { team: Team }) {
  // Results land through the day and the odds each morning; read at request time (the query is cached).
  await connection();
  const data = await getTeamPage(team.abbr, todayET());
  if (!data) notFound();
  return <TeamView data={data} color={readableTeamColor(team)} />;
}

/** The team's header, then its season streaming in. Unknown teams get the shared "No such team". */
function TeamPage({ abbr }: { abbr: string }) {
  const team = teamForSlug(abbr);
  if (!team) notFound();
  const color = readableTeamColor(team);
  return (
    <>
      <p className="eyebrow">
        {team.conference === "East" ? "Eastern" : "Western"} Conference · {team.division}
      </p>
      <h1 className="mt-3 font-display text-5xl leading-[0.95] font-extrabold uppercase sm:text-7xl">
        <span className="block text-2xl text-muted-foreground sm:text-3xl">{team.city}</span>
        {team.name}
      </h1>
      <span aria-hidden className="mt-5 block h-[3px] w-20 rounded-full" style={{ background: color, boxShadow: `0 0 16px ${color}` }} />
      <Suspense fallback={<TeamSkeleton />}>
        <Season team={team} />
      </Suspense>
    </>
  );
}

/**
 * One team's season: rating, odds, the model's picks on its games, upcoming games, stats. Other
 * casings of the abbreviation are redirected to lowercase by proxy.ts before this renders.
 */
export default function Page({ params }: PageProps<"/teams/[abbr]">) {
  return (
    <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 pt-28 pb-20 sm:px-6">
      <Suspense fallback={<TeamSkeleton header />}>{params.then(({ abbr }) => <TeamPage abbr={abbr} />)}</Suspense>
    </main>
  );
}

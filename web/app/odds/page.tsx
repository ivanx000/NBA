import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { OddsView } from "@/components/odds/odds-view";
import { PerformanceSkeleton } from "@/components/skeleton";
import { getSeasonOdds } from "@/lib/db/queries";
import { pageMeta } from "@/lib/site";

export const metadata: Metadata = pageMeta({
  title: "Season odds · NBA Game Predictor",
  description:
    "Every team's chance of the playoffs, the play-in and the title, from 10,000 simulations of the rest of the NBA season, updated every morning.",
  path: "/odds",
});

async function Report() {
  // A new run lands every morning; read at request time (the query itself is cached).
  await connection();
  const report = await getSeasonOdds();
  if (!report) {
    return <p className="mt-10 text-muted-foreground">The first simulation hasn&apos;t run yet. Check back tomorrow morning.</p>;
  }
  return <OddsView report={report} />;
}

export default function Page() {
  return (
    <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-4 pt-28 pb-20 sm:px-6">
      <p className="eyebrow">10,000 seasons</p>
      <h1 className="mt-3 font-display text-5xl leading-[0.95] font-extrabold uppercase sm:text-7xl">Season odds</h1>
      <p className="mt-5 max-w-2xl text-lg text-muted-foreground">
        The rest of the season played out 10,000 times from today&apos;s Elo ratings: projected records, every
        team&apos;s chance of each seed, the play-in, the playoffs and the title.
      </p>
      <Suspense fallback={<PerformanceSkeleton />}>
        <Report />
      </Suspense>
    </main>
  );
}

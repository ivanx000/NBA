import { sql } from "drizzle-orm";
import { notFound } from "next/navigation";
import { connection } from "next/server";
import { Suspense } from "react";

import { BracketView } from "@/components/odds/bracket-view";
import { type BracketGame, buildBracket } from "@/lib/bracket";

/**
 * Dev-only: a past postseason's bracket as of a day (games on or after it count as not played),
 * to look at /odds' bracket before this season reaches its postseason. ?season=2025-26&day=2026-05-01
 */
async function Preview({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  await connection();
  const { season = "2025-26", day = "2026-05-01" } = await searchParams;
  const { getDb } = await import("@/lib/db/client");
  const result = await getDb().execute(sql`select game_id, game_date::text as game_date, home_team_id, away_team_id,
      home_score, away_score from games where season = ${season} and season_type in ('playin', 'playoffs')
      and game_date <= ${day}::date + 3 order by game_id`);
  const list = (Array.isArray(result) ? result : (result as { rows: unknown[] }).rows) as Record<string, unknown>[];
  const games: BracketGame[] = list.map((r) => {
    const played = String(r.game_date) < day;
    return {
      gameId: String(r.game_id),
      gameDate: String(r.game_date),
      status: played ? "final" : "scheduled",
      homeTeamId: Number(r.home_team_id),
      awayTeamId: Number(r.away_team_id),
      homeScore: played ? Number(r.home_score) : null,
      awayScore: played ? Number(r.away_score) : null,
    };
  });
  const bracket = buildBracket(games);
  return bracket ? <BracketView bracket={bracket} teams={[]} /> : <p>No postseason games before {day}.</p>;
}

export default function BracketPreviewPage({ searchParams }: PageProps<"/dev/bracket">) {
  if (process.env.NODE_ENV === "production") notFound();
  return (
    <main className="mx-auto w-full max-w-6xl flex-1 px-4 pt-28 pb-20 sm:px-6">
      <Suspense>
        <Preview searchParams={searchParams as Promise<Record<string, string | undefined>>} />
      </Suspense>
    </main>
  );
}

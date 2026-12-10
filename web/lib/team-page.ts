/**
 * One team's season (/teams/[abbr], Phase 17): types and pure helpers. Everything comes from what
 * the daily job already writes: the team's season_odds days (Elo rating, rank that day, odds), its
 * games with their pregame predictions, and its box-score totals (lib/db/queries.ts).
 */
import { TEAM_STATS, type TeamAdvanced, type TeamStatKey } from "@/lib/advanced-stats";
import type { OddsPoint, TeamOdds } from "@/lib/odds";
import { type Metrics, metrics } from "@/lib/performance";
import type { ProjectedScore } from "@/lib/score";
import type { GameStatus } from "@/lib/slate";
import { type Conference, getTeam, type Team } from "@/lib/teams";

/** The team's URL slug: its abbreviation in lowercase ("lal"). */
export function teamSlug(abbr: string): string {
  return abbr.toLowerCase();
}

/** "/teams/lal" */
export function teamPath(abbr: string): string {
  return `/teams/${teamSlug(abbr)}`;
}

/** The team a slug names, only in its canonical (lowercase) form. */
export function teamForSlug(slug: string): Team | undefined {
  return slug === slug.toLowerCase() ? getTeam(slug) : undefined;
}

/** The Elo rating going into a day, and the team's place among the 30 that day (1 = best). */
export interface RatingPoint {
  asOf: string;
  rating: number;
  rank: number;
}

/** One of the team's games this season, from the team's side. */
export interface TeamGame {
  gameId: string;
  gameDate: string;
  tipoffUtc: string | null;
  status: GameStatus;
  seasonType: string;
  atHome: boolean;
  opponentId: number;
  pointsFor: number | null;
  pointsAgainst: number | null;
  /** The model's pregame chance this team wins (null: no prediction). */
  winProb: number | null;
  /** Elo's pregame chance this team wins (null: not stored). */
  eloWinProb: number | null;
  source: "live" | "backfill" | null;
  /** The projected score (Phase 18), from the game's home/away view; null when none was published. */
  score?: ProjectedScore | null;
  /** Play-in and playoff games: the stage and series score going in (Phase 19). */
  stage?: string | null;
  /** An "if necessary" game whose series is already over (not shown). */
  decided?: boolean;
}

export interface TeamPageData {
  team: { teamId: number; abbr: string; city: string; name: string; conference: Conference; division: string };
  season: string;
  /** The newest simulation's day (null before the simulator has run this season). */
  asOf: string | null;
  /** The team in the newest simulation, with its rating (null before the first run). */
  odds: TeamOdds | null;
  /** Playoff and title chances each morning this season. */
  oddsHistory: OddsPoint[];
  ratings: RatingPoint[];
  /** In date order. */
  games: TeamGame[];
  /** Season advanced stats with league ranks (null before the team has played). */
  advanced: TeamAdvanced | null;
  /** The league average of each stat (mean over teams; null before anyone has played). */
  leagueAverage: Record<TeamStatKey, number> | null;
}

/** The mean of each stat over the league's teams. */
export function leagueAverage(league: Iterable<TeamAdvanced>): Record<TeamStatKey, number> | null {
  const all = [...league];
  if (!all.length) return null;
  const out = {} as Record<TeamStatKey, number>;
  for (const { key } of TEAM_STATS) out[key] = all.reduce((s, t) => s + t.values[key], 0) / all.length;
  return out;
}

export const won = (g: TeamGame) => g.pointsFor !== null && g.pointsAgainst !== null && g.pointsFor > g.pointsAgainst;

/** Finished regular-season games with a pregame prediction (what /performance grades). */
export function gradedGames(games: readonly TeamGame[]): TeamGame[] {
  return games.filter(
    (g) => g.status === "final" && g.seasonType === "regular" && g.winProb !== null && g.pointsFor !== null && g.pointsAgainst !== null,
  );
}

/** Did the model's pick (the side it gave 50%+) win? Null when it can't be graded. */
export function pickRight(g: TeamGame): boolean | null {
  if (g.winProb === null || g.status !== "final" || g.pointsFor === null || g.pointsAgainst === null) return null;
  return g.winProb >= 0.5 === won(g);
}

export interface ModelRecord {
  /** Graded games. */
  n: number;
  right: number;
  model: Metrics;
  /** Elo on the games where its number is stored. */
  elo: Metrics;
}

/** The model's record on this team's games, next to Elo's on the same games. */
export function modelRecord(games: readonly TeamGame[]): ModelRecord {
  const graded = gradedGames(games);
  const wins = graded.map(won);
  const model = metrics(
    graded.map((g) => g.winProb!),
    wins,
  );
  const withElo = graded.filter((g) => g.eloWinProb !== null);
  const elo = metrics(
    withElo.map((g) => g.eloWinProb!),
    withElo.map(won),
  );
  return { n: graded.length, right: graded.filter((g) => pickRight(g)).length, model, elo };
}

/** The next ``n`` games that haven't started, soonest first. */
export function upcomingGames(games: readonly TeamGame[], n = 5): TeamGame[] {
  return games
    .filter((g) => g.status === "scheduled")
    .sort((a, b) => a.gameDate.localeCompare(b.gameDate) || (a.tipoffUtc ?? "").localeCompare(b.tipoffUtc ?? ""))
    .slice(0, n);
}

/** Finished games, most recent first. */
export function playedGames(games: readonly TeamGame[]): TeamGame[] {
  return games
    .filter((g) => g.status === "final" && g.pointsFor !== null && g.pointsAgainst !== null)
    .sort((a, b) => b.gameDate.localeCompare(a.gameDate) || (b.tipoffUtc ?? "").localeCompare(a.tipoffUtc ?? ""));
}

export interface RatingSummary {
  rating: number;
  rank: number;
  /** Change since the first day of the season's ratings (0 with one day). */
  change: number;
  bestRank: number;
  worstRank: number;
  from: string;
}

/** Where the team stands now and how far it has moved. Null without ratings. */
export function ratingSummary(points: readonly RatingPoint[]): RatingSummary | null {
  if (!points.length) return null;
  const sorted = [...points].sort((a, b) => a.asOf.localeCompare(b.asOf));
  const first = sorted[0];
  const last = sorted.at(-1)!;
  return {
    rating: last.rating,
    rank: last.rank,
    change: last.rating - first.rating,
    bestRank: Math.min(...sorted.map((p) => p.rank)),
    worstRank: Math.max(...sorted.map((p) => p.rank)),
    from: first.asOf,
  };
}

/** A rating change as shown: "+24", "−7", "±0". */
export function fmtRatingChange(d: number): string {
  const r = Math.round(d);
  return r > 0 ? `+${r}` : r < 0 ? `−${Math.abs(r)}` : "±0";
}

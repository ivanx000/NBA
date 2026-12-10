/**
 * Season odds from the season simulator (ml/src/tipoff/simulate, table season_odds): types and
 * pure helpers for /odds.
 */
import type { BracketGame } from "@/lib/bracket";
import type { Conference } from "@/lib/teams";

export interface TeamOdds {
  teamId: number;
  abbr: string;
  city: string;
  name: string;
  conference: Conference;
  winsNow: number;
  lossesNow: number;
  winsMean: number;
  lossesMean: number;
  winsP10: number;
  winsP90: number;
  /** Chance of each conference seed, 1..15. */
  seedProbs: number[];
  top6Prob: number;
  playinProb: number;
  playoffProb: number;
  round2Prob: number;
  confFinalsProb: number;
  finalsProb: number;
  titleProb: number;
  /** Elo rating going into the simulation's day. */
  rating: number;
}

export interface OddsPoint {
  asOf: string;
  teamId: number;
  playoffProb: number;
  titleProb: number;
}

export interface SeasonOddsReport {
  season: string;
  asOf: string;
  nSims: number;
  method: string;
  teams: TeamOdds[];
  /** The same teams about a week earlier (null before the season's second week). */
  weekAgo: { asOf: string; teams: Record<number, TeamOdds> } | null;
  history: OddsPoint[];
  /** The season's play-in and playoff games so far, any status (empty before the postseason). */
  postseason?: BracketGame[];
}

/**
 * A chance as a whole percent. Never "0%" or "100%": the simulation can't rule anything in or out.
 * "—" means it happened in none of the simulated seasons.
 */
export function fmtProb(p: number): string {
  if (p <= 0) return "—";
  if (p < 0.005) return "<1%";
  if (p >= 0.995) return ">99%";
  return `${Math.round(p * 100)}%`;
}

/** Change in percentage points, e.g. "+4", "−3"; "" when it rounds to zero. */
export function fmtDelta(now: number, before: number | undefined): string {
  if (before === undefined) return "";
  const d = Math.round((now - before) * 100);
  if (d === 0) return "";
  return d > 0 ? `+${d}` : `−${Math.abs(d)}`;
}

/** A conference's teams in projected order: most projected wins, then playoff chance. */
export function conferenceTable(teams: TeamOdds[], conference: Conference): TeamOdds[] {
  return teams
    .filter((t) => t.conference === conference)
    .sort((a, b) => b.winsMean - a.winsMean || b.playoffProb - a.playoffProb || a.abbr.localeCompare(b.abbr));
}

/** The seed the team is most likely to finish with (1-based). */
export function likeliestSeed(t: TeamOdds): number {
  let best = 0;
  t.seedProbs.forEach((p, i) => {
    if (p > t.seedProbs[best]) best = i;
  });
  return best + 1;
}

/** One team's odds over the season, in date order, for the trend chart. */
export function teamHistory(history: OddsPoint[], teamId: number): OddsPoint[] {
  return history.filter((h) => h.teamId === teamId).sort((a, b) => a.asOf.localeCompare(b.asOf));
}

/** "52–30" from fractional projected wins and losses that add up to 82. */
export function projectedRecord(t: Pick<TeamOdds, "winsMean" | "lossesMean">): string {
  const games = Math.round(t.winsMean + t.lossesMean);
  const w = Math.round(t.winsMean);
  return `${w}–${games - w}`;
}

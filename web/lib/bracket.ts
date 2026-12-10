/**
 * The postseason bracket for /odds (Phase 19), built from the season's play-in and playoff games
 * (game ids carry the bracket: lib/postseason.ts) and the season simulator's chances.
 *
 * Round 1's series ``k`` (0-3 East, 4-7 West) is seed ``k % 4 + 1`` against ``8 - k % 4``; the
 * higher seed is at home in games 1, 2, 5 and 7.
 */
import { type Conference, seriesInfo } from "@/lib/postseason";

export interface BracketGame {
  gameId: string;
  gameDate: string;
  status: string;
  homeTeamId: number;
  awayTeamId: number;
  homeScore: number | null;
  awayScore: number | null;
}

export interface BracketSeries {
  key: string;
  round: number;
  conference: Conference | null;
  /** The higher seed first. */
  teams: [number, number];
  wins: [number, number];
  winner: number | null;
  /** The next game not yet final (null once the series is over). */
  next: BracketGame | null;
}

export interface PlayInGame {
  key: string;
  stage: string;
  conference: Conference;
  game: BracketGame;
  winner: number | null;
}

export interface Bracket {
  playIn: PlayInGame[];
  /** Series by round (1-4), in bracket order within each conference (East first). */
  rounds: BracketSeries[][];
  /** Regular-season seed by team id, for teams in round 1. */
  seeds: Map<number, number>;
}

const HIGHER_AT_HOME = new Set(["1", "2", "5", "7"]);
// Round 1 in bracket order: 1 v 8, 4 v 5 (their winners meet), then 3 v 6, 2 v 7.
const ROUND1_ORDER = [0, 3, 2, 1];

const isFinal = (g: BracketGame) => g.status === "final" && g.homeScore !== null && g.awayScore !== null;
const winnerOf = (g: BracketGame) => (g.homeScore! > g.awayScore! ? g.homeTeamId : g.awayTeamId);

/** The bracket so far; null before the season has any play-in or playoff game. */
export function buildBracket(games: readonly BracketGame[]): Bracket | null {
  const playIn: PlayInGame[] = [];
  const bySeries = new Map<string, BracketGame[]>();
  for (const g of games) {
    const info = seriesInfo(g.gameId);
    if (!info) continue;
    if (info.kind === "playin") {
      playIn.push({ key: info.key, stage: info.stage, conference: info.conference!, game: g, winner: isFinal(g) ? winnerOf(g) : null });
    } else {
      bySeries.set(info.key, [...(bySeries.get(info.key) ?? []), g]);
    }
  }
  if (!playIn.length && !bySeries.size) return null;

  const rounds: BracketSeries[][] = [[], [], [], []];
  const seeds = new Map<number, number>();
  for (const [key, list] of bySeries) {
    const info = seriesInfo(list[0].gameId)!;
    const sorted = [...list].sort((a, b) => a.gameId.localeCompare(b.gameId));
    const ref = sorted[0];
    const higherHome = HIGHER_AT_HOME.has(ref.gameId[9]);
    const teams: [number, number] = higherHome ? [ref.homeTeamId, ref.awayTeamId] : [ref.awayTeamId, ref.homeTeamId];
    const wins: [number, number] = [0, 0];
    for (const g of sorted.filter(isFinal)) wins[winnerOf(g) === teams[0] ? 0 : 1] += 1;
    const winner = wins[0] >= 4 ? teams[0] : wins[1] >= 4 ? teams[1] : null;
    const next = winner === null ? (sorted.find((g) => !isFinal(g)) ?? null) : null;
    rounds[info.round - 1].push({ key, round: info.round, conference: info.conference, teams, wins, winner, next });
    if (info.round === 1) {
      const k = Number(key[8]) % 4;
      seeds.set(teams[0], k + 1);
      seeds.set(teams[1], 8 - k);
    }
  }
  const order = (s: BracketSeries) => {
    const k = Number(s.key[8]);
    return s.round === 1 ? Math.floor(k / 4) * 4 + ROUND1_ORDER.indexOf(k % 4) : k;
  };
  for (const r of rounds) r.sort((a, b) => order(a) - order(b));
  playIn.sort((a, b) => a.key.localeCompare(b.key));
  return { playIn, rounds, seeds };
}

/** How many series each round has per conference (the Finals: one in all). */
export const SLOTS = [4, 2, 1, 1];

/** A conference's series in ``round`` (1-3), with null for slots not set yet. */
export function conferenceRound(bracket: Bracket, conference: Conference, round: number): (BracketSeries | null)[] {
  const out: (BracketSeries | null)[] = Array.from({ length: SLOTS[round - 1] }, () => null);
  for (const s of bracket.rounds[round - 1]) {
    if (s.conference !== conference) continue;
    const k = Number(s.key[8]) % SLOTS[round - 1];
    out[round === 1 ? ROUND1_ORDER.indexOf(k) : k] = s;
  }
  return out;
}

/** "BOS leads 2–1", "Series tied 1–1", "BOS won 4–2", "" before game 1. */
export function seriesLine(s: BracketSeries, abbr: (id: number) => string): string {
  const [a, b] = s.wins;
  if (a + b === 0) return "";
  if (a === b) return `Series tied ${a}–${b}`;
  const [lead, hi, lo] = a > b ? [s.teams[0], a, b] : [s.teams[1], b, a];
  return `${abbr(lead)} ${hi >= 4 ? "won" : "leads"} ${hi}–${lo}`;
}

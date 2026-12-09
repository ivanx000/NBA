/**
 * The projected score (Phase 18): the margin and total models' prediction for a game, published as
 * `score_predictions` (docs/ML_PLAN.md section 6c). Home points = (total + margin) / 2, away points =
 * (total - margin) / 2. Pure helpers for showing and grading it.
 *
 * Wording: "projected score" and "margin". No sportsbook lines, no comparison to them.
 */

export interface ProjectedScore {
  homePts: number;
  awayPts: number;
  /** Home minus away. */
  margin: number;
  total: number;
  /** 80% ranges: the real margin and total should land inside about 8 times in 10. */
  marginRange: [number, number];
  totalRange: [number, number];
  /** Baselines kept beside it for grading: Elo's margin and the league's recent scoring level. */
  eloMargin: number | null;
  levelTotal: number | null;
  source: "live" | "backfill";
}

/** Margins under this many points show as "Even" (the margin model's favorite can disagree with the
 * win model's only on games this close). */
export const EVEN_BELOW = 1;

/** Whole points for display. Rounded separately; a projection can show a tie when it's Even. */
export function roundedScore(s: ProjectedScore): { home: number; away: number } {
  return { home: Math.round(s.homePts), away: Math.round(s.awayPts) };
}

/** "BOS by 4", or "Even" under one point. */
export function marginText(s: Pick<ProjectedScore, "margin">, homeAbbr: string, awayAbbr: string): string {
  if (Math.abs(s.margin) < EVEN_BELOW) return "Even";
  const by = Math.max(1, Math.round(Math.abs(s.margin)));
  return `${s.margin > 0 ? homeAbbr : awayAbbr} by ${by}`;
}

/** The same score from one team's side: its points, the opponent's, its margin and range. */
export function sideScore(s: ProjectedScore, atHome: boolean) {
  const flip = (r: [number, number]): [number, number] => [-r[1], -r[0]];
  return {
    pointsFor: atHome ? s.homePts : s.awayPts,
    pointsAgainst: atHome ? s.awayPts : s.homePts,
    margin: atHome ? s.margin : -s.margin,
    marginRange: atHome ? s.marginRange : flip(s.marginRange),
  };
}

/** "112–108" from a team's side, whole points. */
export function sideScoreText(s: ProjectedScore, atHome: boolean): string {
  const r = roundedScore(s);
  return atHome ? `${r.home}–${r.away}` : `${r.away}–${r.home}`;
}

export const inRange = (v: number, [lo, hi]: [number, number]) => v >= lo && v <= hi;

/** One finished game with its projected score, for grading. */
export interface ScoredGame {
  homeScore: number;
  awayScore: number;
  score: ProjectedScore;
}

export interface ScoreGrades {
  n: number;
  /** Mean absolute error of the margin, the model's and Elo's (null without Elo margins). */
  marginMae: number;
  eloMarginMae: number | null;
  /** Mean absolute error of the total, the model's and the league scoring level's. */
  totalMae: number;
  levelTotalMae: number | null;
  /** Each team's points, mean absolute error. */
  pointsMae: number;
  /** Share of real margins and totals inside their 80% ranges. */
  marginCovered: number;
  totalCovered: number;
  /** Share of games where the projected margin's favorite won (Even games count as misses). */
  pickedWinner: number;
}

const mean = (xs: number[]) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : NaN);

/** Grades for a set of finished games (null when none). Baselines are graded on the games that have them. */
export function scoreGrades(games: readonly ScoredGame[]): ScoreGrades | null {
  if (!games.length) return null;
  const margin = (g: ScoredGame) => g.homeScore - g.awayScore;
  const total = (g: ScoredGame) => g.homeScore + g.awayScore;
  const withElo = games.filter((g) => g.score.eloMargin !== null);
  const withLevel = games.filter((g) => g.score.levelTotal !== null);
  return {
    n: games.length,
    marginMae: mean(games.map((g) => Math.abs(margin(g) - g.score.margin))),
    eloMarginMae: withElo.length ? mean(withElo.map((g) => Math.abs(margin(g) - (g.score.eloMargin ?? 0)))) : null,
    totalMae: mean(games.map((g) => Math.abs(total(g) - g.score.total))),
    levelTotalMae: withLevel.length ? mean(withLevel.map((g) => Math.abs(total(g) - (g.score.levelTotal ?? 0)))) : null,
    pointsMae: mean(
      games.flatMap((g) => [Math.abs(g.homeScore - g.score.homePts), Math.abs(g.awayScore - g.score.awayPts)]),
    ),
    marginCovered: mean(games.map((g) => (inRange(margin(g), g.score.marginRange) ? 1 : 0))),
    totalCovered: mean(games.map((g) => (inRange(total(g), g.score.totalRange) ? 1 : 0))),
    pickedWinner: mean(
      games.map((g) => (Math.abs(g.score.margin) >= EVEN_BELOW && g.score.margin > 0 === margin(g) > 0 ? 1 : 0)),
    ),
  };
}

/** A database row of current_score_predictions (snake_case, numbers possibly as strings) as a ProjectedScore. */
export function toProjectedScore(r: Record<string, unknown>): ProjectedScore | null {
  const num = (v: unknown) => (v === null || v === undefined ? null : Number(v));
  const margin = num(r.margin);
  const total = num(r.total);
  if (margin === null || total === null) return null;
  return {
    homePts: num(r.home_pts) ?? (total + margin) / 2,
    awayPts: num(r.away_pts) ?? (total - margin) / 2,
    margin,
    total,
    marginRange: [num(r.margin_lo) ?? margin, num(r.margin_hi) ?? margin],
    totalRange: [num(r.total_lo) ?? total, num(r.total_hi) ?? total],
    eloMargin: num(r.elo_margin),
    levelTotal: num(r.level_total),
    source: (r.score_source ?? r.source) === "live" ? "live" : "backfill",
  };
}

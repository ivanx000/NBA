import { describe, expect, it } from "vitest";

import {
  marginText,
  type ProjectedScore,
  roundedScore,
  scoreGrades,
  sideScore,
  sideScoreText,
  toProjectedScore,
} from "./score";

const score = (margin: number, total = 226, extra: Partial<ProjectedScore> = {}): ProjectedScore => ({
  homePts: (total + margin) / 2,
  awayPts: (total - margin) / 2,
  margin,
  total,
  marginRange: [margin - 17, margin + 17],
  totalRange: [total - 24, total + 24],
  eloMargin: margin - 1,
  levelTotal: 228,
  source: "live",
  ...extra,
});

describe("display", () => {
  it("rounds each side and names the favorite by whole points", () => {
    expect(roundedScore(score(4.2))).toEqual({ home: 115, away: 111 });
    expect(marginText(score(4.2), "BOS", "NYK")).toBe("BOS by 4");
    expect(marginText(score(-6.6), "BOS", "NYK")).toBe("NYK by 7");
    expect(marginText(score(1.2), "BOS", "NYK")).toBe("BOS by 1");
  });

  it("calls anything under a point Even", () => {
    expect(marginText(score(0.9), "BOS", "NYK")).toBe("Even");
    expect(marginText(score(-0.4), "BOS", "NYK")).toBe("Even");
  });

  it("flips to the away team's side", () => {
    const s = score(5);
    expect(sideScore(s, false)).toEqual({ pointsFor: 110.5, pointsAgainst: 115.5, margin: -5, marginRange: [-22, 12] });
    expect(sideScoreText(s, false)).toBe("111–116");
    expect(sideScoreText(s, true)).toBe("116–111");
  });
});

describe("scoreGrades", () => {
  it("grades margin, total, points, ranges and winners against the baselines", () => {
    const g = scoreGrades([
      { homeScore: 120, awayScore: 110, score: score(6, 226) }, // margin off 4, total off 4
      { homeScore: 100, awayScore: 104, score: score(2, 210) }, // wrong side; margin off 6
    ])!;
    expect(g.n).toBe(2);
    expect(g.marginMae).toBe(5);
    expect(g.eloMarginMae).toBe(5); // Elo's margins are 5 and 1: off by 5 and 5
    expect(g.totalMae).toBe(5); // off 4 and 6
    expect(g.levelTotalMae).toBe((2 + 24) / 2);
    expect(g.pickedWinner).toBe(0.5);
    expect(g.marginCovered).toBe(1);
    expect(scoreGrades([])).toBeNull();
  });

  it("counts an Even projection as no pick", () => {
    expect(scoreGrades([{ homeScore: 101, awayScore: 100, score: score(0.5) }])!.pickedWinner).toBe(0);
  });
});

describe("toProjectedScore", () => {
  it("reads a database row (numbers may come as strings) and needs margin and total", () => {
    const s = toProjectedScore({ margin: "3.5", total: 220, home_pts: 111.75, away_pts: "108.25", margin_lo: -14,
                                 margin_hi: 21, total_lo: 196, total_hi: 244, elo_margin: null, level_total: 227,
                                 score_source: "backfill" })!; // prettier-ignore
    expect([s.margin, s.awayPts, s.marginRange, s.eloMargin, s.source]).toEqual([3.5, 108.25, [-14, 21], null, "backfill"]);
    expect(toProjectedScore({ margin: null, total: 220 })).toBeNull();
  });
});

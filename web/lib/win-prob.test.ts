import { describe, expect, it } from "vitest";

import {
  chartPath,
  clockLabel,
  gameLength,
  leadSwings,
  momentLabel,
  periodMarks,
  periodStart,
  type WinProbability,
  winnersLow,
} from "./win-prob";

const base: WinProbability = {
  gameId: "0022600101",
  period: 4,
  clock: 0,
  homeScore: 110,
  awayScore: 104,
  homeWinProb: 1,
  pregameProb: 0.6,
  isFinal: true,
  points: [
    [0, 0.6, 0, 0],
    [700, 0.7, 20, 14],
    [1500, 0.3, 50, 60],
    [2400, 0.55, 90, 89],
    [2880, 1, 110, 104],
  ],
  updatedAt: "2026-12-11T03:00:00Z",
  source: "live",
};

describe("win probability", () => {
  it("knows where periods start and how long the game ran", () => {
    expect(periodStart(1)).toBe(0);
    expect(periodStart(5)).toBe(2880);
    expect(periodStart(6)).toBe(3180);
    expect(gameLength(base.points)).toBe(2880);
    expect(gameLength([[3000, 0.5, 100, 100]], 5)).toBe(3180);
    expect(periodMarks(3180).map((m) => m.label)).toEqual(["Q1", "Q2", "Q3", "Q4", "OT"]);
  });

  it("labels the clock", () => {
    expect(clockLabel({ period: 3, clock: 252, isFinal: false })).toBe("Q3 4:12");
    expect(clockLabel({ period: 2, clock: 0, isFinal: false })).toBe("End of Q2");
    expect(clockLabel({ period: 6, clock: 48, isFinal: false })).toBe("2OT 0:48");
    expect(clockLabel({ period: 5, clock: 0, isFinal: true })).toBe("Final/OT");
    expect(clockLabel(base)).toBe("Final");
    expect(momentLabel(0)).toBe("Tip-off");
    expect(momentLabel(1)).toBe("Q1 11:59");
    expect(momentLabel(1500)).toBe("Q3 11:00");
    expect(momentLabel(2900)).toBe("OT 4:40");
  });

  it("finds the winner's low point and the swings", () => {
    expect(winnersLow(base)).toEqual({ side: "home", prob: 0.3, elapsed: 1500 });
    expect(winnersLow({ ...base, isFinal: false })).toBeNull();
    const wire = { ...base, points: base.points.map(([t, , h, a]) => [t, 0.8, h, a]) as WinProbability["points"] };
    expect(winnersLow(wire)).toBeNull();
    expect(leadSwings(base.points)).toBe(2);
  });

  it("draws home 100% at the top", () => {
    expect(chartPath([[0, 1, 0, 0], [2880, 0, 1, 2]], 2880, 100, 50)).toBe("M0.0,0.0L100.0,50.0");
  });
});

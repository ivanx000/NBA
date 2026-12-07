import { describe, expect, it } from "vitest";

import { conferenceTable, fmtDelta, fmtProb, likeliestSeed, projectedRecord, type TeamOdds, teamHistory } from "./odds";

function team(over: Partial<TeamOdds>): TeamOdds {
  return {
    teamId: 1,
    abbr: "AAA",
    city: "A",
    name: "As",
    conference: "East",
    winsNow: 10,
    lossesNow: 5,
    winsMean: 50,
    lossesMean: 32,
    winsP10: 44,
    winsP90: 56,
    seedProbs: [0.5, 0.3, 0.2, ...Array(12).fill(0)],
    top6Prob: 1,
    playinProb: 0,
    playoffProb: 1,
    round2Prob: 0.6,
    confFinalsProb: 0.3,
    finalsProb: 0.2,
    titleProb: 0.1,
    rating: 1500,
    ...over,
  };
}

describe("fmtProb", () => {
  it("never shows 0% or 100%", () => {
    expect(fmtProb(0)).toBe("—");
    expect(fmtProb(0.0001)).toBe("<1%");
    expect(fmtProb(0.004)).toBe("<1%");
    expect(fmtProb(0.006)).toBe("1%");
    expect(fmtProb(0.426)).toBe("43%");
    expect(fmtProb(0.994)).toBe("99%");
    expect(fmtProb(0.995)).toBe(">99%");
    expect(fmtProb(1)).toBe(">99%");
  });
});

describe("fmtDelta", () => {
  it("shows whole points with a sign, and nothing for no change", () => {
    expect(fmtDelta(0.55, 0.5)).toBe("+5");
    expect(fmtDelta(0.4, 0.5)).toBe("−10");
    expect(fmtDelta(0.5, 0.502)).toBe("");
    expect(fmtDelta(0.5, undefined)).toBe("");
  });
});

describe("conferenceTable", () => {
  it("keeps one conference, most projected wins first", () => {
    const rows = conferenceTable(
      [
        team({ teamId: 1, abbr: "LOW", winsMean: 30 }),
        team({ teamId: 2, abbr: "WST", conference: "West", winsMean: 60 }),
        team({ teamId: 3, abbr: "TOP", winsMean: 55 }),
        team({ teamId: 4, abbr: "TIE", winsMean: 30, playoffProb: 0.2 }),
      ],
      "East",
    );
    expect(rows.map((r) => r.abbr)).toEqual(["TOP", "LOW", "TIE"]);
  });
});

describe("helpers", () => {
  it("finds the likeliest seed (1-based)", () => {
    expect(likeliestSeed(team({ seedProbs: [0.1, 0.2, 0.6, 0.1, ...Array(11).fill(0)] }))).toBe(3);
  });
  it("rounds the projected record to the season's games", () => {
    expect(projectedRecord({ winsMean: 51.6, lossesMean: 30.4 })).toBe("52–30");
  });
  it("orders one team's history by date", () => {
    const h = [
      { asOf: "2026-11-02", teamId: 1, playoffProb: 0.5, titleProb: 0.1 },
      { asOf: "2026-11-01", teamId: 1, playoffProb: 0.4, titleProb: 0.1 },
      { asOf: "2026-11-01", teamId: 2, playoffProb: 0.9, titleProb: 0.3 },
    ];
    expect(teamHistory(h, 1).map((p) => p.asOf)).toEqual(["2026-11-01", "2026-11-02"]);
  });
});

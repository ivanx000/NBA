import { describe, expect, it } from "vitest";

import { seriesContext, seriesInfo, type SeriesGame } from "./postseason";

const BOS = 1;
const NYK = 2;
const abbr = (id: number) => (id === BOS ? "BOS" : "NYK");

describe("seriesInfo", () => {
  it("reads the round, conference and game from playoff ids", () => {
    expect(seriesInfo("0042500101")).toMatchObject({ kind: "playoffs", round: 1, conference: "East", gameNumber: 1, stage: "East First Round" });
    expect(seriesInfo("0042500147")).toMatchObject({ conference: "West", gameNumber: 7 });
    expect(seriesInfo("0042500223")?.stage).toBe("West Conference Semifinals");
    expect(seriesInfo("0042500201")?.conference).toBe("East");
    expect(seriesInfo("0042500311")?.stage).toBe("West Conference Finals");
    expect(seriesInfo("0042500402")).toMatchObject({ stage: "NBA Finals", conference: null, gameNumber: 2 });
  });

  it("names the play-in games", () => {
    expect(seriesInfo("0052500101")?.stage).toBe("East Play-In: 7 vs 8");
    expect(seriesInfo("0052500111")?.stage).toBe("East Play-In: 9 vs 10");
    expect(seriesInfo("0052500121")?.stage).toBe("West Play-In: 7 vs 8");
    expect(seriesInfo("0052500211")?.stage).toBe("West Play-In: for the 8 seed");
  });

  it("is null for other games", () => {
    expect(seriesInfo("0022500101")).toBeNull();
    expect(seriesInfo("0062500001")).toBeNull();
  });
});

describe("seriesContext", () => {
  const g = (n: number, homeWon: boolean): SeriesGame => ({
    gameId: `004250010${n}`,
    homeTeamId: n <= 2 || n === 5 || n === 7 ? BOS : NYK,
    awayTeamId: n <= 2 || n === 5 || n === 7 ? NYK : BOS,
    homeScore: homeWon ? 110 : 100,
    awayScore: homeWon ? 100 : 110,
  });
  const game = (n: number) => ({ gameId: `004250010${n}`, homeTeamId: g(n, true).homeTeamId, awayTeamId: g(n, true).awayTeamId });

  it("counts only earlier games of the series", () => {
    const finished = [g(1, true), g(2, false), g(3, true), g(4, true)]; // BOS 1-0, 1-1, NYK 2-1, NYK 3-1
    expect(seriesContext(game(1), finished, abbr)?.label).toBe("East First Round · Game 1");
    expect(seriesContext(game(3), finished, abbr)?.label).toBe("East First Round · Game 3 · Series tied 1–1");
    const g5 = seriesContext(game(5), finished, abbr)!;
    expect([g5.home, g5.away, g5.decided]).toEqual([1, 3, false]);
    expect(g5.label).toBe("East First Round · Game 5 · NYK leads 3–1");
  });

  it("marks games after a team has four wins", () => {
    const finished = [g(1, false), g(2, false), g(3, true), g(4, true)]; // NYK sweeps
    const g5 = seriesContext(game(5), finished, abbr)!;
    expect(g5.decided).toBe(true);
    expect(g5.label).toContain("NYK won 4–0");
  });

  it("ignores other series and regular-season games", () => {
    const other = { ...g(1, true), gameId: "0042500111" };
    expect(seriesContext(game(2), [other], abbr)?.label).toBe("East First Round · Game 2");
    expect(seriesContext({ gameId: "0022500001", homeTeamId: BOS, awayTeamId: NYK }, [], abbr)).toBeNull();
  });
});

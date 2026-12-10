import { describe, expect, it } from "vitest";

import { type BracketGame, buildBracket, conferenceRound, seriesLine } from "./bracket";

let day = 0;
function game(gameId: string, home: number, away: number, homeWon: boolean | null): BracketGame {
  day += 1;
  return {
    gameId,
    gameDate: `2027-04-${String(day).padStart(2, "0")}`,
    status: homeWon === null ? "scheduled" : "final",
    homeTeamId: home,
    awayTeamId: away,
    homeScore: homeWon === null ? null : homeWon ? 110 : 100,
    awayScore: homeWon === null ? null : homeWon ? 100 : 110,
  };
}

/** Games 1-n of a series where ``high`` (the higher seed) wins the games in ``highWins``. */
function series(prefix: string, high: number, low: number, results: (boolean | null)[]): BracketGame[] {
  return results.map((highWon, i) => {
    const n = i + 1;
    const highHome = [1, 2, 5, 7].includes(n);
    const homeWon = highWon === null ? null : highHome === highWon;
    return game(`${prefix}${n}`, highHome ? high : low, highHome ? low : high, homeWon);
  });
}

describe("buildBracket", () => {
  it("is null without postseason games", () => {
    expect(buildBracket([game("0022600001", 1, 2, true)])).toBeNull();
  });

  it("reads series, seeds, scores and the next game", () => {
    const games = [
      ...series("004260010", 10, 18, [true, true, true, true]), // 1 v 8: swept
      ...series("004260011", 20, 27, [true, false, null]), // 2 v 7: 1-1, game 3 next
      ...series("004260013", 40, 50, [false]), // 4 v 5: the 5 seed leads
      game("0052600101", 70, 80, true),
    ];
    const b = buildBracket(games)!;
    expect(b.playIn.map((p) => [p.stage, p.winner])).toEqual([["East Play-In: 7 vs 8", 70]]);
    const [s18, s45, s27] = b.rounds[0];
    expect([s18.teams, s18.wins, s18.winner, s18.next]).toEqual([[10, 18], [4, 0], 10, null]);
    expect(s45.teams).toEqual([40, 50]); // bracket order: 1 v 8, 4 v 5, 3 v 6, 2 v 7
    expect(s27.wins).toEqual([1, 1]);
    expect(s27.next?.gameId).toBe("0042600113");
    expect([b.seeds.get(10), b.seeds.get(18), b.seeds.get(20), b.seeds.get(27), b.seeds.get(50)]).toEqual([1, 8, 2, 7, 5]);
    const east = conferenceRound(b, "East", 1);
    expect(east.map((s) => s?.teams[0] ?? null)).toEqual([10, 40, null, 20]);
    expect(conferenceRound(b, "West", 2)).toEqual([null, null]);
  });

  it("puts the higher seed first even when the series starts on the road", () => {
    const b = buildBracket(series("004260040", 30, 60, [null, null, true]).slice(2))!;
    expect(b.rounds[3][0].teams).toEqual([30, 60]);
  });
});

describe("seriesLine", () => {
  const abbr = (id: number) => `T${id}`;
  const s = (wins: [number, number]) => ({ key: "", round: 1, conference: null, teams: [1, 2] as [number, number], wins, winner: null, next: null });
  it("says who leads", () => {
    expect(seriesLine(s([0, 0]), abbr)).toBe("");
    expect(seriesLine(s([2, 2]), abbr)).toBe("Series tied 2–2");
    expect(seriesLine(s([1, 3]), abbr)).toBe("T2 leads 3–1");
    expect(seriesLine(s([4, 2]), abbr)).toBe("T1 won 4–2");
  });
});

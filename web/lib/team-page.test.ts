import { describe, expect, it } from "vitest";

import type { TeamAdvanced } from "./advanced-stats";
import {
  fmtRatingChange,
  gradedGames,
  leagueAverage,
  modelRecord,
  pickRight,
  playedGames,
  ratingSummary,
  type TeamGame,
  teamForSlug,
  teamPath,
  upcomingGames,
} from "./team-page";

function game(over: Partial<TeamGame>): TeamGame {
  return {
    gameId: "g",
    gameDate: "2026-11-01",
    tipoffUtc: "2026-11-01T23:30:00.000Z",
    status: "final",
    seasonType: "regular",
    atHome: true,
    opponentId: 1610612738,
    pointsFor: 110,
    pointsAgainst: 100,
    winProb: 0.6,
    eloWinProb: 0.55,
    source: "live",
    ...over,
  };
}

describe("slugs", () => {
  it("uses the lowercase abbreviation", () => {
    expect(teamPath("LAL")).toBe("/teams/lal");
  });
  it("only accepts the canonical form", () => {
    expect(teamForSlug("lal")?.abbr).toBe("LAL");
    expect(teamForSlug("LAL")).toBeUndefined();
    expect(teamForSlug("xyz")).toBeUndefined();
  });
});

describe("grading", () => {
  it("grades finished regular-season games with a prediction", () => {
    const games = [
      game({ gameId: "a" }),
      game({ gameId: "b", winProb: null }),
      game({ gameId: "c", status: "scheduled", pointsFor: null, pointsAgainst: null }),
      game({ gameId: "d", seasonType: "cup-final" }),
    ];
    expect(gradedGames(games).map((g) => g.gameId)).toEqual(["a"]);
  });

  it("calls a pick right when the favored side won", () => {
    expect(pickRight(game({ winProb: 0.6 }))).toBe(true);
    expect(pickRight(game({ winProb: 0.4 }))).toBe(false);
    expect(pickRight(game({ winProb: 0.4, pointsFor: 90 }))).toBe(true);
    expect(pickRight(game({ status: "scheduled" }))).toBeNull();
  });

  it("compares the model with Elo on the same games", () => {
    const r = modelRecord([
      game({ gameId: "a", winProb: 0.7, eloWinProb: 0.4 }),
      game({ gameId: "b", winProb: 0.3, eloWinProb: null, pointsFor: 90 }),
    ]);
    expect(r.n).toBe(2);
    expect(r.right).toBe(2);
    expect(r.model.accuracy).toBe(1);
    expect(r.elo.n).toBe(1);
    expect(r.elo.accuracy).toBe(0);
  });
});

describe("game lists", () => {
  const games = [
    game({ gameId: "old", gameDate: "2026-11-01" }),
    game({ gameId: "new", gameDate: "2026-11-03" }),
    game({ gameId: "next", gameDate: "2026-11-05", status: "scheduled", pointsFor: null, pointsAgainst: null }),
    game({ gameId: "soon", gameDate: "2026-11-04", status: "scheduled", pointsFor: null, pointsAgainst: null }),
    game({ gameId: "live", gameDate: "2026-11-04", status: "live" }),
  ];
  it("lists upcoming games soonest first", () => {
    expect(upcomingGames(games).map((g) => g.gameId)).toEqual(["soon", "next"]);
    expect(upcomingGames(games, 1)).toHaveLength(1);
  });
  it("lists played games most recent first", () => {
    expect(playedGames(games).map((g) => g.gameId)).toEqual(["new", "old"]);
  });
});

describe("ratingSummary", () => {
  it("is null without ratings", () => {
    expect(ratingSummary([])).toBeNull();
  });
  it("reads the latest day and the change since the first", () => {
    const s = ratingSummary([
      { asOf: "2026-11-02", rating: 1540, rank: 4 },
      { asOf: "2026-10-20", rating: 1500, rank: 15 },
      { asOf: "2026-11-01", rating: 1560, rank: 2 },
    ]);
    expect(s).toEqual({ rating: 1540, rank: 4, change: 40, bestRank: 2, worstRank: 15, from: "2026-10-20" });
  });
  it("formats changes with a sign", () => {
    expect(fmtRatingChange(23.6)).toBe("+24");
    expect(fmtRatingChange(-7.2)).toBe("−7");
    expect(fmtRatingChange(0.3)).toBe("±0");
  });
});

describe("leagueAverage", () => {
  it("is null for an empty league", () => {
    expect(leagueAverage([])).toBeNull();
  });
  it("averages each stat over teams", () => {
    const t = (offRating: number) => ({ values: { offRating }, ranks: {}, games: 1, of: 2 }) as unknown as TeamAdvanced;
    expect(leagueAverage([t(110), t(120)])?.offRating).toBe(115);
  });
});

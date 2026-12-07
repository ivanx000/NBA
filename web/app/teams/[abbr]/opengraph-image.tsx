import { ImageResponse } from "next/og";

import { ballDataUri } from "@/lib/ball-mark-svg";
import { getSeasonOdds } from "@/lib/db/queries";
import { fmtProb } from "@/lib/odds";
import { readableTeamColor } from "@/lib/team-colors";
import { teamForSlug } from "@/lib/team-page";

export const alt = "NBA Game Predictor: a team's rating and season odds";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const BG = "#02040a";

/** The link preview for a team: its name in its color, its record, rating and season odds. */
export default async function Image({ params }: { params: Promise<{ abbr: string }> }) {
  const { abbr } = await params;
  const team = teamForSlug(abbr);
  const report = team ? await getSeasonOdds().catch(() => null) : null;
  const odds = report?.teams.find((t) => t.teamId === team?.team_id) ?? null;
  const rank = odds ? [...report!.teams].sort((a, b) => b.rating - a.rating).findIndex((t) => t.teamId === odds.teamId) + 1 : null;
  const color = team ? readableTeamColor(team) : "#5b8cff";
  const tiles: [string, string][] = odds
    ? [
        ["Record", `${odds.winsNow}–${odds.lossesNow}`],
        ["Elo", `${Math.round(odds.rating)} · #${rank}`],
        ["Playoffs", fmtProb(odds.playoffProb)],
        ["Title", fmtProb(odds.titleProb)],
      ]
    : [];

  return new ImageResponse(
    (
      <div
        style={{
          display: "flex",
          flexDirection: "column",
          width: "100%",
          height: "100%",
          padding: "64px 72px",
          background: `radial-gradient(ellipse 80% 60% at 50% 0%, #1d428a 0%, ${BG} 70%)`,
          color: "#f3f6fc",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", fontSize: 26, letterSpacing: 4, color: "#ff4d5e", textTransform: "uppercase" }}>
          {team ? `${team.conference === "East" ? "Eastern" : "Western"} Conference · ${team.city}` : "NBA Game Predictor"}
        </div>
        <div style={{ display: "flex", marginTop: 24, fontSize: 120, fontWeight: 800, lineHeight: 1, textTransform: "uppercase", color }}>
          {team?.name ?? "Teams"}
        </div>
        <div style={{ display: "flex", flex: 1 }} />
        {tiles.length > 0 && (
          <div style={{ display: "flex", gap: 56 }}>
            {tiles.map(([label, value]) => (
              <div key={label} style={{ display: "flex", flexDirection: "column", borderTop: `4px solid ${color}`, paddingTop: 14 }}>
                <span style={{ fontSize: 22, letterSpacing: 3, color: "#a8b3cc", textTransform: "uppercase" }}>{label}</span>
                <span style={{ fontSize: 56, fontWeight: 800 }}>{value}</span>
              </div>
            ))}
          </div>
        )}
        <div style={{ display: "flex", justifyContent: "space-between", marginTop: 36, fontSize: 24, color: "#a8b3cc" }}>
          <span style={{ display: "flex", alignItems: "center", gap: 12, fontWeight: 800, color: "#f3f6fc", letterSpacing: 2 }}>
            <img src={ballDataUri("#f3f6fc")} width={30} height={30} alt="" />
            NBA GAME PREDICTOR
          </span>
          <span>Season odds from 10,000 simulations</span>
        </div>
      </div>
    ),
    size,
  );
}

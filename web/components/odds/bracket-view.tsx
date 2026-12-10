import Link from "next/link";

import { type Bracket, type BracketSeries, conferenceRound, seriesLine } from "@/lib/bracket";
import { shortDate } from "@/lib/dates";
import { fmtProb, type TeamOdds } from "@/lib/odds";
import type { Conference } from "@/lib/postseason";
import { readableTeamColor } from "@/lib/team-colors";
import { teamPath } from "@/lib/team-page";
import { requireTeam } from "@/lib/teams";

import "./bracket.css";

const ROUND_NAMES = ["First round", "Semifinals", "Conference finals", "NBA Finals"];
const abbr = (id: number) => requireTeam(id).abbr;

/** A team's chance of winning a series in ``round``: reaching the next round. */
function advanceChance(t: TeamOdds | undefined, round: number): number | null {
  if (!t) return null;
  return [t.round2Prob, t.confFinalsProb, t.finalsProb, t.titleProb][round - 1];
}

function SeriesCard({ s, round, odds, seeds }: { s: BracketSeries | null; round: number; odds: Map<number, TeamOdds>; seeds: Map<number, number> }) {
  if (!s) {
    return (
      <div className="bracket-series bracket-series--empty">
        <span>To be decided</span>
      </div>
    );
  }
  const line = seriesLine(s, abbr);
  return (
    <div className="bracket-series" data-over={s.winner !== null || undefined}>
      {s.teams.map((id, i) => {
        const team = requireTeam(id);
        const chance = advanceChance(odds.get(id), round);
        const out = s.winner !== null && s.winner !== id;
        return (
          <Link key={id} href={teamPath(team.abbr)} className="bracket-team" data-out={out || undefined} data-won={s.winner === id || undefined}>
            <span className="bracket-team__dot" style={{ background: readableTeamColor(team) }} aria-hidden />
            <span className="bracket-team__seed tabular">{seeds.get(id) ?? ""}</span>
            <span className="bracket-team__abbr">{team.abbr}</span>
            <span className="bracket-team__wins tabular">{s.wins[i]}</span>
            <span className="bracket-team__chance tabular" title="Chance to win the series">
              {s.winner === null && chance !== null ? fmtProb(chance) : ""}
            </span>
          </Link>
        );
      })}
      <p className="bracket-series__note tabular">
        {line || "Series starts"}
        {s.next && ` · Game ${s.next.gameId[9]} ${shortDate(s.next.gameDate)}`}
      </p>
    </div>
  );
}

function ConferenceBracket({ bracket, conference, odds }: { bracket: Bracket; conference: Conference; odds: Map<number, TeamOdds> }) {
  const playIn = bracket.playIn.filter((p) => p.conference === conference);
  return (
    <section className="bracket-conf" aria-label={`${conference === "East" ? "Eastern" : "Western"} Conference bracket`}>
      <h3 className="eyebrow">{conference === "East" ? "Eastern" : "Western"} Conference</h3>
      {playIn.length > 0 && (
        <ul className="bracket-playin tabular">
          {playIn.map((p) => (
            <li key={p.key}>
              <span className="bracket-muted">{p.stage.replace(`${conference} Play-In: `, "Play-in, ")}</span>
              <Link href={`/game/${p.game.gameId}`}>
                {abbr(p.game.awayTeamId)} @ {abbr(p.game.homeTeamId)}
              </Link>
              <span>{p.winner ? `${abbr(p.winner)} won` : shortDate(p.game.gameDate)}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="bracket-rounds">
        {[1, 2, 3].map((round) => (
          <div key={round} className="bracket-round">
            <p className="bracket-round__name">{ROUND_NAMES[round - 1]}</p>
            <div className="bracket-round__list">
              {conferenceRound(bracket, conference, round).map((s, i) => (
                <SeriesCard key={s?.key ?? `empty-${round}-${i}`} s={s} round={round} odds={odds} seeds={bracket.seeds} />
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

/** /odds once the postseason starts: the real bracket, series scores and each team's chance to advance. */
export function BracketView({ bracket, teams }: { bracket: Bracket; teams: TeamOdds[] }) {
  const odds = new Map(teams.map((t) => [t.teamId, t]));
  const finals = bracket.rounds[3][0] ?? null;
  return (
    <section className="bracket" aria-labelledby="bracket">
      <h2 id="bracket" className="eyebrow">
        Postseason bracket
      </h2>
      <p className="bracket-muted bracket-small">
        Real results so far; the percentages are each team&apos;s chance to win the series, from the simulation that keeps
        every game already played.
      </p>
      <div className="bracket-confs">
        <ConferenceBracket bracket={bracket} conference="East" odds={odds} />
        <ConferenceBracket bracket={bracket} conference="West" odds={odds} />
      </div>
      <div className="bracket-finals">
        <p className="bracket-round__name">{ROUND_NAMES[3]}</p>
        <SeriesCard s={finals} round={4} odds={odds} seeds={bracket.seeds} />
      </div>
    </section>
  );
}

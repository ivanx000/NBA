import { getLivePlayerLines } from "@/lib/db/queries";

const GAME_ID = /^\d{10}$/;

/** One game's live player lines (the game page polls this while the game is on). */
export async function GET(_request: Request, ctx: RouteContext<"/api/live-player-lines/[id]">) {
  const { id } = await ctx.params;
  if (!GAME_ID.test(id)) return Response.json({ error: "bad game id" }, { status: 400 });
  const row = await getLivePlayerLines(id);
  if (!row) return Response.json({ error: "no live lines yet" }, { status: 404 });
  return Response.json(row, { headers: { "Cache-Control": "public, max-age=10" } });
}

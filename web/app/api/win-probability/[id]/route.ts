import { getWinProbability } from "@/lib/db/queries";

const GAME_ID = /^\d{10}$/;

/** One game's win-probability chart (the game page polls this while the game is on). */
export async function GET(_request: Request, ctx: RouteContext<"/api/win-probability/[id]">) {
  const { id } = await ctx.params;
  if (!GAME_ID.test(id)) return Response.json({ error: "bad game id" }, { status: 400 });
  const row = await getWinProbability(id);
  if (!row) return Response.json({ error: "no chart yet" }, { status: 404 });
  return Response.json(row, { headers: { "Cache-Control": "public, max-age=10" } });
}

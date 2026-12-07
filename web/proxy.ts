import { type NextRequest, NextResponse } from "next/server";

/**
 * Team pages live at the lowercase abbreviation (/teams/lal). Any other casing (/teams/LAL) gets a
 * permanent redirect here, before rendering, so it's a real 308 rather than a client-side hop.
 */
export function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const lower = pathname.toLowerCase();
  if (lower === pathname) return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = lower;
  return NextResponse.redirect(url, 308);
}

export const config = {
  matcher: "/teams/:abbr",
};

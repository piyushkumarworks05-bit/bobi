import { NextResponse, type NextFetchEvent, type NextRequest } from "next/server";
import { clerkMiddleware, createRouteMatcher } from "@clerk/nextjs/server";
import { HOSTED, AUTH_CONFIGURED, DEMO_ALLOWED } from "@/config";
import { DEMO_COOKIE } from "@/lib/auth";

/**
 * Protects /app/* (Next 16 renamed middleware to proxy).
 * - Clerk configured: signed-in users pass; so does the demo cookie while demo is allowed (mock data).
 * - Not configured: the demo cookie is the only way in.
 */
const isApp = createRouteMatcher(["/app(.*)"]);
const hasDemo = (req: NextRequest) => DEMO_ALLOWED && req.cookies.get(DEMO_COOKIE)?.value === "1";

const clerk = AUTH_CONFIGURED
  ? clerkMiddleware(
      async (auth, req) => {
        if (!isApp(req) || hasDemo(req)) return;
        await auth.protect();
      },
      { signInUrl: "/sign-in", signUpUrl: "/sign-up" },
    )
  : null;

export function proxy(req: NextRequest, event: NextFetchEvent) {
  if (HOSTED) return NextResponse.next(); // Private data requires a verified API token.
  if (clerk) return clerk(req, event);
  if (isApp(req) && !hasDemo(req)) {
    const url = new URL("/sign-in", req.url);
    url.searchParams.set("redirect_url", `${req.nextUrl.pathname}${req.nextUrl.search}`);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: [
    // Everything except Next internals and static files (Clerk's recommended matcher).
    "/((?!_next|[^?]*\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
  ],
};

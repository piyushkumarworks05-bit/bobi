/**
 * Auth behind one small interface so the vendor can be swapped (BUILD_PROMPT.md §4).
 *
 * - `AuthProvider` is what the rest of the app talks to: who is signed in, a session token for the
 *   API, and sign-out. Clerk is one implementation (components/auth/AuthRoot.tsx); demo mode is
 *   the other. Replacing Clerk means writing another bridge that registers an `AuthProvider`.
 * - `api.ts` is not React, so the active provider is also kept in a module-level slot that
 *   `getAuthToken()` reads.
 */

export type AuthUser = { name: string; detail: string; initial: string };

export interface AuthProvider {
  kind: "supabase" | "clerk" | "demo" | "none";
  user: AuthUser | null;
  /** Session token for `Authorization: Bearer`, or null when there is none (demo mode). */
  getToken(): Promise<string | null>;
  signOut(): Promise<void>;
}

/** Cookie that lets a visitor into /app without an account. Read by src/proxy.ts. */
export const DEMO_COOKIE = "bobi_demo";

const DEMO_MAX_AGE = 60 * 60 * 24 * 7; // a week

export function startDemo() {
  document.cookie = `${DEMO_COOKIE}=1; path=/; max-age=${DEMO_MAX_AGE}; samesite=lax`;
}

export function endDemo() {
  document.cookie = `${DEMO_COOKIE}=; path=/; max-age=0; samesite=lax`;
}

export function hasDemoCookie() {
  return typeof document !== "undefined" && document.cookie.split("; ").includes(`${DEMO_COOKIE}=1`);
}

/** Only same-site app paths are honoured as a return address, never another host. */
export function safeReturnPath(raw: string | null | undefined) {
  if (!raw) return "/app";
  try {
    const url = new URL(raw, "http://local");
    if (url.origin !== "http://local") {
      // Clerk passes absolute URLs; accept them only for this origin.
      if (typeof window === "undefined" || url.origin !== window.location.origin) return "/app";
    }
    return url.pathname.startsWith("/app") ? `${url.pathname}${url.search}` : "/app";
  } catch {
    return "/app";
  }
}

export const demoProvider: AuthProvider = {
  kind: "demo",
  user: { name: "Demo", detail: "Sample data", initial: "D" },
  getToken: async () => null,
  signOut: async () => {
    endDemo();
    window.location.assign("/");
  },
};

export const noProvider: AuthProvider = {
  kind: "none",
  user: null,
  getToken: async () => null,
  signOut: async () => window.location.assign("/"),
};

let active: AuthProvider = noProvider;

export function registerAuthProvider(p: AuthProvider) {
  active = p;
}

/** Called by api.ts before every request. */
export function getAuthToken(): Promise<string | null> {
  return active.getToken().catch(() => null);
}

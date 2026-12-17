"use client";

/**
 * Client half of auth: puts the active AuthProvider in React context and in the module slot that
 * api.ts reads. ClerkBridge is the only file that touches Clerk's client hooks.
 */
import { createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth, useUser } from "@clerk/nextjs";
import { usePathname } from "next/navigation";
import { getClient } from "@/lib/supabase";
import { DEMO_ALLOWED } from "@/config";
import { demoProvider, hasDemoCookie, noProvider, registerAuthProvider, type AuthProvider } from "@/lib/auth";

const useIsoLayoutEffect = typeof window === "undefined" ? useEffect : useLayoutEffect;

const AuthContext = createContext<AuthProvider>(noProvider);

export const useAuthSession = () => useContext(AuthContext);

function Provide({ value, children }: { value: AuthProvider; children: ReactNode }) {
  // Layout effect: runs before any child's useEffect, so the first API call already has the token.
  useIsoLayoutEffect(() => registerAuthProvider(value), [value]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

function useDemoCookie() {
  const [demo, setDemo] = useState(false);
  useIsoLayoutEffect(() => setDemo(DEMO_ALLOWED && hasDemoCookie()), []);
  return demo;
}

/** No auth vendor configured: the only way in is the demo cookie. */
export function DemoBridge({ children }: { children: ReactNode }) {
  const demo = useDemoCookie();
  return <Provide value={demo ? demoProvider : noProvider}>{children}</Provide>;
}

export function SupabaseBridge({ children }: { children: ReactNode }) {
  const path = usePathname();
  const [session, setSession] = useState<AuthProvider | null>(null);
  const inApp = path === "/app" || path.startsWith("/app/");
  useEffect(() => {
    if (!inApp) return;
    if (hasDemoCookie()) {
      setSession(demoProvider);
      return;
    }
    const client = getClient();
    const { data } = client.auth.onAuthStateChange((event, current) => {
      if (!current) {
        setSession(null);
        window.location.replace(event === "SIGNED_OUT" ? "/" : "/sign-in?redirect_url=" + encodeURIComponent(path));
        return;
      }
      const email = current.user.email || "Account";
      setSession({
        kind: "supabase",
        user: { name: email.split("@")[0], detail: email, initial: email[0].toUpperCase() },
        getToken: async () => (await client.auth.getSession()).data.session?.access_token ?? null,
        signOut: async () => { await client.auth.signOut({ scope: "local" }); },
      });
    });
    return () => data.subscription.unsubscribe();
  }, [inApp, path]);
  if (!inApp) return <>{children}</>;
  if (!session) return <p role="status" className="p-8">Checking your session…</p>;
  return <Provide value={session}>{children}</Provide>;
}

export function ClerkBridge({ children }: { children: ReactNode }) {
  const { isLoaded, isSignedIn, getToken, signOut } = useAuth();
  const { user } = useUser();
  const demo = useDemoCookie();

  // getToken() before Clerk has loaded returns null; queue callers until it is ready instead.
  const waiting = useRef<(() => void)[]>([]);
  useEffect(() => {
    if (!isLoaded) return;
    waiting.current.splice(0).forEach((resolve) => resolve());
  }, [isLoaded]);

  const loadedRef = useRef(isLoaded);
  loadedRef.current = isLoaded;
  const live = useRef({ isSignedIn, getToken });
  live.current = { isSignedIn, getToken };

  const value = useMemo<AuthProvider>(() => {
    // Until Clerk has loaded we don't know who is signed in yet: hold API calls rather than send
    // them without a token, then answer from whatever Clerk settles on.
    if (!isLoaded && !demo) {
      return {
        ...noProvider,
        getToken: async () => {
          if (!loadedRef.current) await new Promise<void>((r) => waiting.current.push(r));
          return live.current.isSignedIn ? live.current.getToken() : null;
        },
      };
    }
    if (isSignedIn) {
      const name = user?.fullName || user?.firstName || user?.primaryEmailAddress?.emailAddress || "Your account";
      const detail = user?.primaryEmailAddress?.emailAddress ?? "Signed in";
      return {
        kind: "clerk",
        user: { name, detail: detail === name ? "Signed in" : detail, initial: name.trim().charAt(0).toUpperCase() || "Y" },
        getToken: async () => {
          if (!loadedRef.current) await new Promise<void>((r) => waiting.current.push(r));
          return getToken();
        },
        signOut: () => signOut({ redirectUrl: "/" }),
      };
    }
    if (demo) return demoProvider;
    return noProvider;
  }, [isLoaded, isSignedIn, user, demo, getToken, signOut]);

  return <Provide value={value}>{children}</Provide>;
}

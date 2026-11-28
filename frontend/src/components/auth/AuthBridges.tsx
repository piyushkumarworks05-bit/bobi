"use client";

/**
 * Client half of auth: puts the active AuthProvider in React context and in the module slot that
 * api.ts reads. ClerkBridge is the only file that touches Clerk's client hooks.
 */
import { createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth, useUser } from "@clerk/nextjs";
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

  const value = useMemo<AuthProvider>(() => {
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
  }, [isSignedIn, user, demo, getToken, signOut]);

  return <Provide value={value}>{children}</Provide>;
}

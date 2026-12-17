import type { ReactNode } from "react";
import { ClerkProvider } from "@clerk/nextjs";
import { HOSTED, AUTH_CONFIGURED } from "@/config";
import { SupabaseBridge, ClerkBridge, DemoBridge } from "./AuthBridges";

/**
 * Wraps the routes that need auth (/sign-in, /sign-up, /app). The landing page stays outside it,
 * so it never loads the auth vendor's script. Clerk is mounted only when its key is present.
 */
export function AuthRoot({ children }: { children: ReactNode }) {
  if (HOSTED) return <SupabaseBridge>{children}</SupabaseBridge>;
  if (!AUTH_CONFIGURED) return <DemoBridge>{children}</DemoBridge>;
  return (
    <ClerkProvider signInUrl="/sign-in" signUpUrl="/sign-up" signInFallbackRedirectUrl="/app" signUpFallbackRedirectUrl="/app">
      <ClerkBridge>{children}</ClerkBridge>
    </ClerkProvider>
  );
}

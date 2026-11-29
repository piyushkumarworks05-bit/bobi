"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ArrowRight, Loader2 } from "lucide-react";
import { SignIn, SignUp } from "@clerk/nextjs";
import { AUTH_CONFIGURED, DEMO_ALLOWED } from "@/config";
import { safeReturnPath, startDemo } from "@/lib/auth";
import { Field, Input } from "@/components/ui/Form";

export type AuthMode = "sign-in" | "sign-up";

const primary =
  "inline-flex h-12 w-full items-center justify-center gap-2 rounded-full bg-ink px-6 text-body font-medium text-on-ink " +
  "transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97] disabled:pointer-events-none disabled:opacity-60";
const secondary =
  "inline-flex h-12 w-full items-center justify-center gap-2.5 rounded-full bg-surface px-6 text-body font-medium text-fg " +
  "shadow-[inset_0_0_0_1px_var(--line)] transition-[box-shadow,transform] duration-[160ms] active:scale-[0.97] " +
  "disabled:pointer-events-none disabled:opacity-50";

/**
 * Clerk's widget, restyled to the design tokens. Clerk's own CSS is unlayered, so it beats
 * Tailwind's layered utilities: overrides go in as style objects, which Clerk applies last.
 */
const pill = { height: 48, borderRadius: 9999, fontSize: 16, fontWeight: 500, textTransform: "none" as const };
const appearance = {
  variables: {
    colorPrimary: "var(--ink)",
    colorPrimaryForeground: "var(--on-ink)",
    colorForeground: "var(--text)",
    colorMutedForeground: "var(--text-2)",
    colorBackground: "var(--surface)",
    colorInput: "var(--surface)",
    colorInputForeground: "var(--text)",
    colorNeutral: "var(--text)",
    borderRadius: "14px",
    fontFamily: "var(--font-sans)",
    fontSize: "16px",
  },
  elements: {
    rootBox: { width: "100%" },
    cardBox: { width: "100%", maxWidth: "none", boxShadow: "none", border: "none", background: "transparent", borderRadius: 0 },
    card: { background: "transparent", boxShadow: "none", border: "none", padding: 0, gap: 24 },
    header: { display: "none" },
    footer: { display: "none" },
    socialButtonsBlockButton: { ...pill, background: "var(--surface)", color: "var(--text)", boxShadow: "inset 0 0 0 1px var(--line)" },
    formButtonPrimary: { ...pill, background: "var(--ink)", backgroundImage: "none", color: "var(--on-ink)", boxShadow: "none" },
    formFieldInput: { height: 48, borderRadius: 14, fontSize: 16, background: "var(--surface)", color: "var(--text)", boxShadow: "inset 0 0 0 1px var(--line)" },
    formFieldLabel: { fontSize: 14, fontWeight: 500, color: "var(--text)" },
    dividerLine: { background: "var(--line)" },
    dividerText: { color: "var(--text-2)" },
  },
};

function GoogleMark() {
  return (
    <svg aria-hidden width="18" height="18" viewBox="0 0 48 48">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  );
}

function Divider({ children }: { children: string }) {
  return (
    <div className="flex items-center gap-3 text-meta text-fg-2">
      <span aria-hidden className="h-px flex-1 bg-line" />
      {children}
      <span aria-hidden className="h-px flex-1 bg-line" />
    </div>
  );
}

function DemoButton({ prominent }: { prominent: boolean }) {
  const router = useRouter();
  const params = useSearchParams();
  const [busy, setBusy] = useState(false);
  return (
    <button
      type="button"
      disabled={busy}
      onClick={() => {
        setBusy(true);
        startDemo();
        router.push(safeReturnPath(params.get("redirect_url")));
      }}
      className={prominent ? primary : secondary}
    >
      {busy && <Loader2 aria-hidden size={18} className="animate-spin" />}
      Continue with demo
      {!busy && <ArrowRight aria-hidden size={18} strokeWidth={1.75} />}
    </button>
  );
}

/** The form before sign-in is switched on: shown, but honestly disabled. */
function NotConfigured({ mode }: { mode: AuthMode }) {
  return (
    <fieldset disabled aria-describedby="auth-off" className="flex flex-col gap-4">
      <legend className="sr-only">{mode === "sign-in" ? "Sign in with an account" : "Create an account"}</legend>
      <p id="auth-off" className="rounded-[14px] bg-surface px-4 py-3 text-ui text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]">
        Accounts aren&rsquo;t switched on yet. Use the demo to try BOBI with sample data.
      </p>
      <button type="button" className={secondary}>
        <GoogleMark />
        Continue with Google
      </button>
      <Field label="Email" htmlFor="auth-email">
        <Input id="auth-email" type="email" autoComplete="email" placeholder="you@company.com" />
      </Field>
      <button type="button" className={primary}>
        {mode === "sign-in" ? "Continue" : "Create account"}
      </button>
    </fieldset>
  );
}

export function AuthForm({ mode }: { mode: AuthMode }) {
  if (!AUTH_CONFIGURED) {
    return (
      <div className="flex flex-col gap-6">
        <DemoButton prominent />
        <Divider>or with an account</Divider>
        <NotConfigured mode={mode} />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      {/* Clerk mounts after its script loads; reserve its height so the page doesn't jump (CLS). */}
      <div className={mode === "sign-in" ? "min-h-[261px]" : "min-h-[348px]"}>
        {mode === "sign-in" ? (
          <SignIn routing="path" path="/sign-in" signUpUrl="/sign-up" fallbackRedirectUrl="/app" appearance={appearance} />
        ) : (
          <SignUp routing="path" path="/sign-up" signInUrl="/sign-in" forceRedirectUrl="/app" appearance={appearance} />
        )}
      </div>
      {DEMO_ALLOWED && (
        <>
          <Divider>or</Divider>
          <DemoButton prominent={false} />
        </>
      )}
    </div>
  );
}

export function SwitchLink({ mode }: { mode: AuthMode }) {
  const [q, href, label] =
    mode === "sign-in" ? ["New to BOBI?", "/sign-up", "Create an account"] : ["Already have an account?", "/sign-in", "Sign in"];
  return (
    <p className="text-ui text-fg-2">
      {q}{" "}
      <Link href={href} className="inline-flex min-h-11 items-center font-medium text-fg underline underline-offset-4">
        {label}
      </Link>
    </p>
  );
}

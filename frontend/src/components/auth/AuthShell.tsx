import Link from "next/link";
import { Suspense } from "react";
import { APP_NAME } from "@/config";
import { authQuestions, questionCount } from "@/components/landing/data";
import { Logo } from "@/components/landing/Logo";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { AuthForm, SwitchLink, type AuthMode } from "./AuthForm";
import { QuestionRotator } from "./QuestionRotator";

const COPY: Record<AuthMode, { title: string; lead: string }> = {
  "sign-in": { title: `Sign in to ${APP_NAME}`, lead: "Pick up where you left off." },
  "sign-up": { title: "Create your account", lead: "Free during early access. No card." },
};

/** Split layout for /sign-in and /sign-up: real question card on the left, the form on the right. */
export function AuthShell({ mode }: { mode: AuthMode }) {
  const c = COPY[mode];
  return (
    <div className="grid min-h-dvh gap-3 p-3 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)] lg:gap-6 lg:p-6">
      <section
        aria-label="How BOBI works"
        className="glass order-2 flex flex-col justify-center rounded-shell px-6 py-12 sm:px-12 lg:order-1 lg:py-16"
      >
        <div className="mx-auto w-full max-w-[460px]">
          <p className="text-meta font-semibold uppercase tracking-[0.12em] text-fg-2">Before any chart</p>
          <h2 className="mt-3 text-[32px] font-semibold leading-[1.08] tracking-[-0.03em] text-balance text-fg sm:text-[40px]">
            It asks before it assumes.
          </h2>
          <p className="mt-4 max-w-[44ch] text-body text-fg-2">
            These are real questions {APP_NAME} asked about a sample sales file, before it showed a single number.
          </p>
          <div className="mt-10">
            <QuestionRotator questions={authQuestions} total={questionCount} />
          </div>
        </div>
      </section>

      <main className="order-1 flex flex-col px-3 py-4 sm:px-8 lg:order-2">
        <div className="flex items-center justify-between">
          <Link href="/" className="inline-flex min-h-11 items-center gap-2.5 text-fg">
            <Logo className="size-8" />
            <span className="text-[17px] font-semibold tracking-[-0.02em]">{APP_NAME}</span>
          </Link>
          <ThemeToggle />
        </div>
        <div className="mx-auto flex w-full max-w-[400px] flex-1 flex-col justify-center py-12">
          <h1 className="text-h2 font-semibold tracking-[-0.025em] text-fg">{c.title}</h1>
          <p className="mt-2 text-body text-fg-2">{c.lead}</p>
          <div className="mt-8">
            <Suspense>
              <AuthForm mode={mode} />
            </Suspense>
          </div>
          <div className="mt-6">
            <SwitchLink mode={mode} />
          </div>
        </div>
        <p className="mx-auto max-w-[400px] text-center text-meta text-fg-2">
          By continuing you agree to the{" "}
          <Link href="/terms" className="underline underline-offset-4">Terms</Link> and{" "}
          <Link href="/privacy" className="underline underline-offset-4">Privacy policy</Link>.
        </p>
      </main>
    </div>
  );
}

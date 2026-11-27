import Link from "next/link";
import { APP_NAME } from "@/config";

/** Placeholder until Phase 3 builds the landing page. */
export default function Home() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-3xl flex-col items-start justify-center gap-6 px-6">
      <p className="text-meta font-medium uppercase tracking-[0.08em] text-fg-2">{APP_NAME} · Phase 1</p>
      <h1 className="text-h2">The landing page arrives in Phase 3.</h1>
      <Link
        href="/styleguide"
        className="inline-flex h-11 items-center rounded-full bg-ink px-5 text-ui font-medium text-on-ink"
      >
        Open the styleguide
      </Link>
    </main>
  );
}

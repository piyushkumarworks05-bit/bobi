import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = { title: "Privacy", robots: { index: false } };

/** Placeholder: the privacy policy has not been written yet. */
export default function Privacy() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-[68ch] flex-col justify-center gap-5 px-6">
      <h1 className="text-h2 font-semibold text-fg">Privacy policy</h1>
      <p className="text-body text-fg-2">This page is a placeholder. The full privacy policy will be published before general release.</p>
      <Link href="/" className="text-ui font-medium text-fg underline underline-offset-4">Back to the home page</Link>
    </main>
  );
}

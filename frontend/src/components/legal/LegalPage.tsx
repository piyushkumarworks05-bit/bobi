import Link from "next/link";
import type { ReactNode } from "react";
import { APP_NAME, CONTACT_HREF } from "@/config";

/** Shared frame for the Privacy and Terms pages: readable measure, plain headings, a way back. */
export function LegalPage({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-[68ch] flex-col gap-8 px-6 py-16">
      <Link href="/" className="text-ui font-medium text-fg-2 hover:text-fg">
        &larr; {APP_NAME}
      </Link>
      <header>
        <h1 className="text-h2 font-semibold text-fg">{title}</h1>
        <p className="mt-2 text-meta text-fg-2">Last updated {updated}</p>
      </header>
      <div className="flex flex-col gap-8 text-body text-fg-2 [&_a]:font-medium [&_a]:text-fg [&_a]:underline [&_a]:underline-offset-4 [&_h2]:mb-2 [&_h2]:text-h3 [&_h2]:font-semibold [&_h2]:text-fg [&_li]:mt-1.5 [&_ul]:list-disc [&_ul]:pl-5">
        {children}
      </div>
      <p className="border-t border-line pt-6 text-ui text-fg-2">
        Questions? <a href={CONTACT_HREF} className="font-medium text-fg underline underline-offset-4">Contact us</a>.
      </p>
    </main>
  );
}

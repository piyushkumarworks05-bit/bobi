import Link from "next/link";
import { APP_NAME, CONTACT_HREF } from "@/config";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { Logo } from "./Logo";

const COLS = [
  {
    title: "Product",
    links: [
      { href: "#how", label: "How it works" },
      { href: "#demo", label: "Demo" },
      { href: "#security", label: "Security" },
      { href: "#pricing", label: "Pricing" },
      { href: "#faq", label: "FAQ" },
    ],
  },
  {
    title: "Company",
    links: [
      { href: CONTACT_HREF, label: "Contact" },
      { href: "/sign-in", label: "Sign in" },
      { href: "/sign-up", label: "Start free" },
    ],
  },
  {
    title: "Legal",
    links: [
      { href: "/privacy", label: "Privacy" },
      { href: "/terms", label: "Terms" },
    ],
  },
];

export function Footer() {
  return (
    <footer className="border-t border-line px-5 pb-10 pt-16 sm:px-8">
      <div className="mx-auto grid max-w-[1200px] gap-12 md:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))]">
        <div>
          <Link href="/" className="inline-flex items-center gap-2.5 text-fg">
            <Logo className="size-7" />
            <span className="text-[17px] font-semibold tracking-[-0.02em]">{APP_NAME}</span>
          </Link>
          <p className="mt-4 max-w-[34ch] text-ui text-fg-2">
            The data analyst that asks before it assumes. In early access.
          </p>
        </div>
        {COLS.map((c) => (
          <nav key={c.title} aria-label={c.title}>
            <h2 className="text-meta font-semibold uppercase tracking-[0.12em] text-fg-2">{c.title}</h2>
            <ul className="mt-4 flex flex-col">
              {c.links.map((l) => (
                <li key={l.label}>
                  <a href={l.href} className="inline-flex min-h-11 items-center text-ui text-fg transition-colors hover:text-fg-2">
                    {l.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <div className="mx-auto mt-14 flex max-w-[1200px] flex-wrap items-center justify-between gap-4 border-t border-line pt-6">
        <p className="text-meta text-fg-2">© 2026 {APP_NAME}</p>
        <div className="flex items-center gap-3">
          <span className="text-meta text-fg-2">Theme</span>
          <ThemeToggle />
        </div>
      </div>
    </footer>
  );
}

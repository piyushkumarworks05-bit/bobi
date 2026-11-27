"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Menu, X } from "lucide-react";
import { APP_NAME } from "@/config";
import { cn } from "@/lib/cn";
import { Logo } from "./Logo";

const LINKS = [
  { href: "#how", label: "How it works" },
  { href: "#different", label: "Why it's different" },
  { href: "#security", label: "Security" },
  { href: "#pricing", label: "Pricing" },
  { href: "#faq", label: "FAQ" },
];

/** Liquid-glass pill. Shrinks once the page scrolls past the top. */
export function Navbar() {
  const [compact, setCompact] = useState(false);
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onScroll = () => setCompact(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    const onClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("pointerdown", onClick);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("pointerdown", onClick);
    };
  }, [open]);

  return (
    <header className="pointer-events-none fixed inset-x-0 top-0 z-50 flex justify-center px-3 pt-3 sm:px-6 sm:pt-4">
      <div ref={menuRef} className="pointer-events-auto relative w-full max-w-[1120px]">
        <nav
          aria-label="Main"
          className={cn(
            "liquid mx-auto flex items-center gap-2 rounded-full pl-4 pr-2 transition-[max-width,height,padding] duration-[220ms] ease-[var(--ease)]",
            compact ? "h-14 max-w-[920px]" : "h-16 max-w-[1120px]",
          )}
        >
          <Link href="/" className="flex shrink-0 items-center gap-2.5 rounded-full pr-2 text-fg" aria-label={`${APP_NAME} home`}>
            <Logo className="size-7" />
            <span className="text-[17px] font-semibold tracking-[-0.02em]">{APP_NAME}</span>
          </Link>

          <ul className="mx-auto hidden items-center gap-1 lg:flex">
            {LINKS.map((l) => (
              <li key={l.href}>
                <a
                  href={l.href}
                  className="inline-flex h-10 items-center rounded-full px-3.5 text-ui font-medium text-fg-2 transition-colors duration-[160ms] hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] hover:text-fg"
                >
                  {l.label}
                </a>
              </li>
            ))}
          </ul>

          <div className="ml-auto flex items-center gap-1 lg:ml-0">
            <Link
              href="/sign-in"
              className="hidden h-11 items-center rounded-full px-4 text-ui font-medium text-fg transition-colors duration-[160ms] hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] sm:inline-flex"
            >
              Sign in
            </Link>
            <Link
              href="/sign-up"
              className="inline-flex h-11 items-center rounded-full bg-ink px-5 text-ui font-medium text-on-ink shadow-[0_8px_24px_-12px_rgba(0,0,0,0.45)] transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97]"
            >
              Start free
            </Link>
            <button
              type="button"
              aria-label={open ? "Close menu" : "Open menu"}
              aria-expanded={open}
              aria-controls="landing-menu"
              onClick={() => setOpen((v) => !v)}
              className="inline-flex size-11 items-center justify-center rounded-full text-fg transition-colors hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] lg:hidden"
            >
              {open ? <X size={20} strokeWidth={1.5} /> : <Menu size={20} strokeWidth={1.5} />}
            </button>
          </div>
        </nav>

        {open && (
          <div
            id="landing-menu"
            className="menu surface absolute inset-x-0 top-[calc(100%+8px)] rounded-card p-2 shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] lg:hidden"
          >
            <ul className="flex flex-col">
              {LINKS.map((l) => (
                <li key={l.href}>
                  <a
                    href={l.href}
                    onClick={() => setOpen(false)}
                    className="flex h-12 items-center rounded-[16px] px-4 text-body font-medium text-fg hover:bg-[color-mix(in_srgb,var(--text)_5%,transparent)]"
                  >
                    {l.label}
                  </a>
                </li>
              ))}
              <li className="mt-1 border-t border-line pt-1 sm:hidden">
                <Link href="/sign-in" className="flex h-12 items-center rounded-[16px] px-4 text-body font-medium text-fg">
                  Sign in
                </Link>
              </li>
            </ul>
          </div>
        )}
      </div>
    </header>
  );
}

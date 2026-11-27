"use client";

import { useEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/cn";

const MAX = 8; // px, BUILD_PROMPT.md §3

type Panel = { node: ReactNode; className: string; depth: number };

/**
 * Floating glass panels that drift with the pointer (max 8px), eased so they lag a little behind
 * the cursor. Fine pointers only; nothing moves for reduced motion.
 */
export function HeroPanels({ panels }: { panels: Panel[] }) {
  const refs = useRef<(HTMLDivElement | null)[]>([]);

  useEffect(() => {
    const fine = window.matchMedia("(pointer: fine)").matches;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (!fine || reduced) return;

    let tx = 0,
      ty = 0,
      x = 0,
      y = 0,
      raf = 0;

    const tick = () => {
      x += (tx - x) * 0.08;
      y += (ty - y) * 0.08;
      refs.current.forEach((el, i) => {
        if (!el) return;
        const d = panels[i]?.depth ?? 1;
        el.style.transform = `translate3d(${(x * MAX * d).toFixed(2)}px, ${(y * MAX * d).toFixed(2)}px, 0)`;
      });
      raf = Math.abs(tx - x) + Math.abs(ty - y) > 0.001 ? requestAnimationFrame(tick) : 0;
    };

    const onMove = (e: PointerEvent) => {
      tx = (e.clientX / window.innerWidth) * 2 - 1;
      ty = (e.clientY / window.innerHeight) * 2 - 1;
      if (!raf) raf = requestAnimationFrame(tick);
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => {
      window.removeEventListener("pointermove", onMove);
      cancelAnimationFrame(raf);
    };
  }, [panels]);

  return (
    <>
      {panels.map((p, i) => (
        <div key={i} className={cn("rise absolute z-10", p.className)} style={{ ["--i" as string]: i + 2 }}>
          <div ref={(el) => void (refs.current[i] = el)} className="will-change-transform">
            {p.node}
          </div>
        </div>
      ))}
    </>
  );
}

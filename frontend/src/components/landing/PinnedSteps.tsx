"use client";

import { useEffect, useRef, type ReactNode } from "react";

export type Step = { n: string; title: string; body: string; visual: ReactNode };

/**
 * GSAP scroll section 2 of 2: the section pins and the visual turns from a messy table into a
 * question card, then an insights dashboard. Large screens with motion only (see globals.css);
 * everywhere else the steps stack, each with its own visual.
 */
export function PinnedSteps({ steps }: { steps: Step[] }) {
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = root.current;
    if (!el) return;
    let revert = () => {};
    let cancelled = false;
    Promise.all([import("gsap"), import("gsap/ScrollTrigger")]).then(([{ gsap }, { ScrollTrigger }]) => {
      if (cancelled) return;
      gsap.registerPlugin(ScrollTrigger);
      const mm = gsap.matchMedia();
      mm.add("(min-width: 1024px) and (prefers-reduced-motion: no-preference)", () => {
        const layers = gsap.utils.toArray<HTMLElement>("[data-layer]", el);
        const texts = gsap.utils.toArray<HTMLElement>("[data-step]", el);
        const bar = el.querySelector<HTMLElement>("[data-progress]");
        gsap.set(layers.slice(1), { autoAlpha: 0, y: 40, scale: 0.96 });
        // Inactive steps stay fully readable (opacity would drop them under 4.5:1); the active one
        // is marked by its heading colour (globals.css, [data-pinned]).
        el.dataset.pinned = "";
        const setActive = (i: number) => texts.forEach((t, j) => t.toggleAttribute("data-active", j === i));
        setActive(0);

        const tl = gsap.timeline({
          defaults: { ease: "power2.inOut", duration: 1 },
          scrollTrigger: {
            trigger: el,
            start: "top top",
            end: () => `+=${window.innerHeight * 2.2}`,
            pin: true,
            scrub: 0.6,
            snap: { snapTo: [0, 0.5, 1], duration: { min: 0.2, max: 0.5 }, ease: "power1.inOut" },
            onUpdate: (self) => setActive(Math.round(self.progress * (texts.length - 1))),
          },
        });
        if (bar) tl.fromTo(bar, { scaleY: 1 / 3 }, { scaleY: 1, ease: "none", duration: 2 }, 0);
        for (let i = 1; i < layers.length; i++) {
          const at = i - 1;
          tl.to(layers[i - 1], { autoAlpha: 0, y: -40, scale: 0.96 }, at)
            .to(layers[i], { autoAlpha: 1, y: 0, scale: 1 }, at);
        }
        return () => {
          delete el.dataset.pinned;
          texts.forEach((t) => t.removeAttribute("data-active"));
        };
      });
      revert = () => mm.revert();
    });
    return () => {
      cancelled = true;
      revert();
    };
  }, []);

  return (
    <div ref={root}>
      {/* Pinned stage (large screens) */}
      <div className="hiw-stage mx-auto h-[100svh] max-w-[1200px] grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] items-center gap-16 px-8">
        <div className="relative flex gap-8">
          <div aria-hidden className="relative w-px shrink-0 bg-line">
            <span data-progress className="absolute inset-0 origin-top bg-ink" style={{ transform: "scaleY(0.3333)" }} />
          </div>
          <ol className="flex flex-col gap-12">
            {steps.map((s) => (
              <li key={s.n} data-step>
                <p className="font-mono text-meta text-fg-2">{s.n}</p>
                <h3 className="mt-2 text-h3 font-semibold text-fg">{s.title}</h3>
                <p className="mt-3 max-w-[44ch] text-body text-fg-2">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
        <div className="relative grid h-[560px] place-items-center">
          {steps.map((s) => (
            <div key={s.n} data-layer className="hiw-layer absolute inset-0 grid place-items-center">
              {s.visual}
            </div>
          ))}
        </div>
      </div>

      {/* Stacked steps (small screens, reduced motion, no JS) */}
      <ol className="hiw-inline mx-auto flex max-w-[1200px] flex-col gap-16 px-5 sm:px-8">
        {steps.map((s, i) => (
          <li key={s.n} className="reveal grid items-center gap-8 lg:grid-cols-2" style={{ ["--i" as string]: i }}>
            <div>
              <p className="font-mono text-meta text-fg-2">{s.n}</p>
              <h3 className="mt-2 text-h3 font-semibold text-fg">{s.title}</h3>
              <p className="mt-3 max-w-[52ch] text-body text-fg-2">{s.body}</p>
            </div>
            <div className="min-w-0">{s.visual}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}

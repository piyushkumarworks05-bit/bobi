"use client";

import { useEffect, useRef } from "react";

/**
 * GSAP scroll section 1 of 2: the statement fills in word by word as it scrolls through the view.
 * Server-rendered text stays fully readable without JS or with reduced motion.
 */
export function ScrubText({ text, className }: { text: string; className?: string }) {
  const ref = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let revert = () => {};
    let cancelled = false;
    Promise.all([import("gsap"), import("gsap/ScrollTrigger")]).then(([{ gsap }, { ScrollTrigger }]) => {
      if (cancelled) return;
      gsap.registerPlugin(ScrollTrigger);
      const ctx = gsap.context(() => {
        gsap.fromTo(
          el.querySelectorAll("[data-word]"),
          { opacity: 0.16 },
          {
            opacity: 1,
            ease: "none",
            stagger: 0.08,
            scrollTrigger: { trigger: el, start: "top 82%", end: "bottom 45%", scrub: 0.6 },
          },
        );
      }, el);
      revert = () => ctx.revert();
    });
    return () => {
      cancelled = true;
      revert();
    };
  }, []);

  const words = text.split(" ");
  return (
    <h2 ref={ref} id="problem-title" className={className}>
      <span className="sr-only">{text}</span>
      {words.map((w, i) => (
        <span key={i} aria-hidden>
          <span data-word>{w}</span>
          {i < words.length - 1 && " "}
        </span>
      ))}
    </h2>
  );
}

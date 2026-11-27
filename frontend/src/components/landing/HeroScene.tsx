"use client";

import { useEffect, useRef, useState, type ComponentType } from "react";
import { cn } from "@/lib/cn";

type SceneProps = { active: boolean; onReady: () => void };

/**
 * The one 3D scene (BUILD_PROMPT.md §1). The static shape below always renders first, so LCP never
 * waits on WebGL. The R3F chunk loads only on capable desktops, after the page is idle, and the
 * render loop stops whenever the hero is off-screen or the tab is hidden.
 * Mobile, low-power devices, Save-Data and reduced motion keep the static shape.
 */
export function HeroScene() {
  const wrap = useRef<HTMLDivElement>(null);
  const [Scene, setScene] = useState<ComponentType<SceneProps> | null>(null);
  const [visible, setVisible] = useState(true);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const nav = navigator as Navigator & { deviceMemory?: number; connection?: { saveData?: boolean } };
    const capable =
      window.matchMedia("(min-width: 768px) and (pointer: fine)").matches &&
      !window.matchMedia("(prefers-reduced-motion: reduce)").matches &&
      !nav.connection?.saveData &&
      (nav.hardwareConcurrency ?? 8) > 4 &&
      (nav.deviceMemory ?? 8) >= 4 &&
      !!document.createElement("canvas").getContext("webgl2");
    if (!capable) return;

    let cancelled = false;
    const load = () =>
      import("./Blob3D").then((m) => {
        if (!cancelled) setScene(() => m.default);
      });
    const idle = window.requestIdleCallback
      ? window.requestIdleCallback(load, { timeout: 2500 })
      : window.setTimeout(load, 1200);
    return () => {
      cancelled = true;
      if (window.cancelIdleCallback) window.cancelIdleCallback(idle as number);
      else clearTimeout(idle as number);
    };
  }, []);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    let onScreen = true;
    const update = () => setVisible(onScreen && document.visibilityState === "visible");
    const io = new IntersectionObserver(([e]) => {
      onScreen = e.isIntersecting;
      update();
    });
    io.observe(el);
    document.addEventListener("visibilitychange", update);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", update);
    };
  }, []);

  return (
    <div ref={wrap} aria-hidden className="pointer-events-none absolute inset-[-12%] -z-0 lg:inset-[-18%]">
      <StaticShape className={cn("transition-opacity duration-[900ms] ease-[var(--ease)]", ready && "opacity-0")} />
      {Scene && (
        <div className={cn("absolute inset-0 opacity-0 transition-opacity duration-[900ms] ease-[var(--ease)]", ready && "opacity-100")}>
          <Scene active={visible} onReady={() => setReady(true)} />
        </div>
      )}
    </div>
  );
}

/** Zero-byte fallback: a frosted chrome blob drawn with gradients. */
function StaticShape({ className }: { className?: string }) {
  return (
    <div className={cn("absolute inset-0 flex items-center justify-center", className)}>
      <div
        className="aspect-square w-[78%] max-w-[640px] rounded-[44%_56%_52%_48%/48%_44%_56%_52%] blur-[2px]
          [background:radial-gradient(60%_55%_at_34%_28%,#ffffff_0%,#eef0f3_22%,#b9bcc3_48%,#6d7179_70%,#2a2c31_92%)]
          shadow-[inset_-40px_-60px_90px_-20px_rgba(13,13,15,0.55),inset_30px_40px_80px_-10px_rgba(255,255,255,0.9),0_60px_120px_-40px_rgba(0,0,0,0.35)]
          dark:opacity-80 dark:[background:radial-gradient(60%_55%_at_34%_28%,#d7d9de_0%,#8b8f97_24%,#43464d_52%,#1c1d21_76%,#0b0c0e_96%)]
          dark:shadow-[inset_-40px_-60px_90px_-20px_rgba(0,0,0,0.8),inset_30px_40px_80px_-10px_rgba(255,255,255,0.18),0_60px_120px_-40px_rgba(0,0,0,0.8)]"
      />
    </div>
  );
}

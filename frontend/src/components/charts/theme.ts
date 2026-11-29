"use client";

import { useEffect, useState } from "react";
import { useTheme, type Theme } from "@/lib/theme";

/**
 * Chart theme (BUILD_PROMPT.md §2.2). Recharts writes colours into SVG attributes, where CSS
 * variables are unreliable, so the hex values live here and follow the nearest theme scope.
 */
export const CATEGORICAL = ["#4F6BED", "#14B8A6", "#F59E0B", "#EC4899", "#8B5CF6", "#0EA5E9", "#84CC16", "#F97316"] as const;
export const OTHER = "#A3A7AE";
export const MAX_SERIES = 6;
export const SEQUENTIAL = ["#EEF2FF", "#C7D2FE", "#818CF8", "#4F46E5", "#312E81"] as const;
export const DIVERGING = ["#DC2626", "#FCA5A5", "#F3F4F6", "#86EFAC", "#16A34A"] as const;

export type ChartTheme = {
  primary: string;
  primaryOnInk: string;
  up: string;
  down: string;
  grid: string;
  gridOnInk: string;
  axis: string;
  axisOnInk: string;
  cursor: string;
};

const themes: Record<Theme, ChartTheme> = {
  light: {
    primary: "#4F6BED",
    primaryOnInk: "#8EA2FF",
    up: "#16A34A",
    down: "#DC2626",
    grid: "rgba(216,218,222,0.6)",
    gridOnInk: "rgba(255,255,255,0.10)",
    axis: "#65696F",
    axisOnInk: "rgba(255,255,255,0.55)",
    cursor: "rgba(13,13,15,0.06)",
  },
  dark: {
    primary: "#4F6BED",
    // On the inverted (light) ink card in dark mode the soft indigo would wash out.
    primaryOnInk: "#4F6BED",
    up: "#4ADE80",
    down: "#F87171",
    grid: "rgba(38,40,44,0.6)",
    gridOnInk: "rgba(13,13,15,0.10)",
    axis: "#808389",
    axisOnInk: "rgba(13,13,15,0.62)", // 0.55 was 4.2:1 on the light ink card; 0.62 reaches 5.3:1
    cursor: "rgba(245,245,246,0.06)",
  },
};

export function useChartTheme(): ChartTheme {
  return themes[useTheme().theme];
}

/** Colour for series i of n. Past MAX_SERIES the caller should group the rest as "Other". */
export function seriesColor(i: number, name?: string) {
  if (name === "Other") return OTHER;
  return CATEGORICAL[i % CATEGORICAL.length];
}

/** Charts animate in once (600ms) unless the visitor prefers reduced motion. */
export function useChartAnimation() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    setOn(!mq.matches);
  }, []);
  return { isAnimationActive: on, animationDuration: 600, animationEasing: "ease-out" as const };
}

export const axisTick = (color: string) => ({ fill: color, fontSize: 12, fontFamily: "var(--font-inter)" });

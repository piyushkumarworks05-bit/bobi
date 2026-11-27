"use client";

import { useEffect, useState } from "react";
import { ApiError } from "@/lib/api";
import { stageHome, useDelayed, useRequiredProject } from "@/lib/project";

/**
 * Loads data that only exists once the project is ready (insights, dashboard).
 * Before that the engine answers 409; the error is shown as-is with a link to the right screen.
 */
export function useReadyData<T>(load: (id: string) => Promise<T>) {
  const { id, status } = useRequiredProject();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const stage = status?.stage;

  useEffect(() => {
    if (!stage) return;
    let live = true;
    setError(null);
    load(id)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again."));
    return () => {
      live = false;
    };
    // Reload when the stage changes (e.g. analysing → ready).
  }, [id, stage]); // eslint-disable-line react-hooks/exhaustive-deps

  const slow = useDelayed(!data && !error);
  const fallback =
    stage === "needs_answers"
      ? { href: stageHome(id, stage), label: "Answer the open questions" }
      : { href: `/app/p/${id}`, label: "Go to overview" };

  return { id, data, error, slow, fallback };
}

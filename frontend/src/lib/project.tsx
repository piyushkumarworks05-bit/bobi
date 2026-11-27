"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { api, ApiError, type ProjectSummary, type Status } from "./api";
import type { Stage } from "./stage";

/** Stages where the engine is working and the status is polled. */
export const BUSY_STAGES: Stage[] = ["checking", "applying", "analysing"];
export const isBusy = (s: Stage | undefined) => !!s && BUSY_STAGES.includes(s);

const POLL_MS = 1500;

type ProjectState = {
  id: string;
  project: ProjectSummary | null;
  status: Status | null;
  error: string | null;
  /** Re-read the project summary and status (after an answer, undo or confirm). */
  refresh: () => Promise<Status | null>;
};

const ProjectContext = createContext<ProjectState | null>(null);

export function ProjectProvider({ id, children }: { id: string; children: ReactNode }) {
  const [project, setProject] = useState<ProjectSummary | null>(null);
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);

  const refresh = useCallback(async () => {
    try {
      const [list, s] = await Promise.all([api.listProjects(), api.getStatus(id)]);
      if (!alive.current) return s;
      setProject(list.projects.find((p) => p.project_id === id) ?? null);
      setStatus(s);
      setError(null);
      return s;
    } catch (e) {
      if (alive.current) setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
      return null;
    }
  }, [id]);

  useEffect(() => {
    alive.current = true;
    refresh();
    return () => {
      alive.current = false;
    };
  }, [refresh]);

  // Poll every 1.5 s while the engine is working.
  const stage = status?.stage;
  useEffect(() => {
    if (!isBusy(stage)) return;
    const t = setInterval(async () => {
      try {
        const s = await api.getStatus(id);
        if (!alive.current) return;
        setStatus(s);
        if (!isBusy(s.stage)) refresh();
      } catch (e) {
        if (alive.current) setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
      }
    }, POLL_MS);
    return () => clearInterval(t);
  }, [stage, id, refresh]);

  return (
    <ProjectContext.Provider value={{ id, project, status, error, refresh }}>{children}</ProjectContext.Provider>
  );
}

/** The open project, or null outside /app/p/[id]. */
export function useProject() {
  return useContext(ProjectContext);
}

export function useRequiredProject() {
  const p = useContext(ProjectContext);
  if (!p) throw new Error("useRequiredProject must be used inside a project route");
  return p;
}

/** Where each stage lives (BUILD_PROMPT.md §5: route by stage). */
export function stageHome(id: string, stage: Stage) {
  if (stage === "needs_answers") return `/app/p/${id}/questions`;
  if (stage === "ready") return `/app/p/${id}/insights`;
  return `/app/p/${id}`;
}

/** True once `active` has been on for longer than `ms` (skeletons only for waits over 300 ms). */
export function useDelayed(active: boolean, ms = 300) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!active) {
      setOn(false);
      return;
    }
    const t = setTimeout(() => setOn(true), ms);
    return () => clearTimeout(t);
  }, [active, ms]);
  return on;
}

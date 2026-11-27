export type Stage = "empty" | "checking" | "applying" | "analysing" | "needs_answers" | "ready" | "failed";

/** Stage → the words the UI shows (BUILD_PROMPT.md §5). */
export const STAGE_LABEL: Record<Stage, string> = {
  empty: "New",
  checking: "Checking",
  applying: "Analysing",
  analysing: "Analysing",
  needs_answers: "Needs your input",
  ready: "Ready",
  failed: "Failed",
};

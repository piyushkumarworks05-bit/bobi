"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { stageHome, useRequiredProject } from "@/lib/project";
import { ErrorState } from "@/components/app/parts";
import { FailedView } from "@/components/app/FailedView";
import { ProgressView } from "@/components/app/ProgressView";
import { UploadFlow } from "@/components/app/UploadFlow";

/** Overview: shows the screen for the project's stage (BUILD_PROMPT.md §5). */
export default function OverviewPage() {
  const { id, status, project, error } = useRequiredProject();
  const router = useRouter();
  const stage = status?.stage;

  useEffect(() => {
    if (stage === "needs_answers" || stage === "ready") router.replace(stageHome(id, stage));
  }, [stage, id, router]);

  if (error && !status) return <ErrorState message={error} action={{ href: "/app", label: "Back to projects" }} />;
  if (!status || stage === "needs_answers" || stage === "ready") return <ProgressView status={null} />;
  if (stage === "empty") return <UploadFlow projectId={id} />;
  if (stage === "failed") return <FailedView error={status.error} />;
  return <ProgressView status={status} filename={project?.filename} />;
}

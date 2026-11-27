import type { Metadata } from "next";
import { UploadFlow } from "@/components/app/UploadFlow";

export const metadata: Metadata = { title: "New analysis" };

export default function NewAnalysisPage() {
  return <UploadFlow />;
}

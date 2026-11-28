import type { Metadata } from "next";
import { AuthShell } from "@/components/auth/AuthShell";

export const metadata: Metadata = { title: "Create your account" };

export default function Page() {
  return <AuthShell mode="sign-up" />;
}

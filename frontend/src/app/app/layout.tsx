import type { Metadata } from "next";
import { AppShell } from "@/components/app/AppShell";
import { AuthRoot } from "@/components/auth/AuthRoot";

export const metadata: Metadata = { title: "App" };

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <AuthRoot>
      <AppShell>{children}</AppShell>
    </AuthRoot>
  );
}

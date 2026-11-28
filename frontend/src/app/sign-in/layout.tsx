import { AuthRoot } from "@/components/auth/AuthRoot";

export default function Layout({ children }: { children: React.ReactNode }) {
  return <AuthRoot>{children}</AuthRoot>;
}

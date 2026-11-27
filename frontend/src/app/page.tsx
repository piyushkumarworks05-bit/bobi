import type { Metadata } from "next";
import { Bento } from "@/components/landing/Bento";
import { BuiltFor } from "@/components/landing/BuiltFor";
import { Compare } from "@/components/landing/Compare";
import { DemoSection } from "@/components/landing/DemoSection";
import { Faq } from "@/components/landing/Faq";
import { FinalCta } from "@/components/landing/FinalCta";
import { Footer } from "@/components/landing/Footer";
import { Hero } from "@/components/landing/Hero";
import { HowItWorks } from "@/components/landing/HowItWorks";
import { LandingEffects } from "@/components/landing/LandingEffects";
import { Navbar } from "@/components/landing/Navbar";
import { Pricing } from "@/components/landing/Pricing";
import { Problem } from "@/components/landing/Problem";
import { Trust } from "@/components/landing/Trust";
import { APP_NAME } from "@/config";

export const metadata: Metadata = {
  title: { absolute: `${APP_NAME} · The data analyst that asks before it assumes` },
  description:
    "Upload a CSV, Excel or JSON file. BOBI asks about anything unclear, keeps your original untouched, and explains what moved and why, with every number traced to its rows.",
};

export default function Home() {
  return (
    <>
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-full focus:bg-ink focus:px-5 focus:py-3 focus:text-on-ink"
      >
        Skip to content
      </a>
      <Navbar />
      <main id="main">
        <Hero />
        <Problem />
        <HowItWorks />
        <DemoSection />
        <Compare />
        <Bento />
        <BuiltFor />
        <Trust />
        <Pricing />
        <Faq />
        <FinalCta />
      </main>
      <Footer />
      <LandingEffects />
    </>
  );
}

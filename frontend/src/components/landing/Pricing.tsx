import Link from "next/link";
import { ArrowRight, Check } from "lucide-react";
import { CONTACT_HREF } from "@/config";
import { ctaPrimary, ctaSecondary } from "./cta";
import { Section, SectionHead } from "./Section";

const INCLUDED = [
  "Upload CSV, Excel or JSON files up to 25 MB",
  "Question cards with the rows behind each one",
  "Verified dataset with full change history",
  "Insights labelled Fact, Correlation or Hypothesis",
  "Dashboards built from your verified data",
];

export function Pricing() {
  return (
    <Section id="pricing" labelledBy="pricing-title">
      <SectionHead
        id="pricing-title"
        eyebrow="Pricing"
        title="Free while we're in early access."
        lede="No card, no trial clock. We'll tell you well before anything changes."
        align="center"
      />
      <div className="reveal surface mx-auto mt-12 max-w-[640px] rounded-shell p-7 sm:p-10">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <h3 className="text-h3 font-semibold text-fg">Early access</h3>
          <p className="text-h4 font-semibold text-fg">Free</p>
        </div>
        <p className="mt-2 text-ui text-fg-2">Everything BOBI does today.</p>
        <ul className="mt-7 flex flex-col gap-3 border-t border-line pt-7">
          {INCLUDED.map((x) => (
            <li key={x} className="flex items-start gap-3 text-ui text-fg">
              <span className="mt-0.5 inline-flex size-5 shrink-0 items-center justify-center rounded-full bg-ink text-on-ink">
                <Check aria-hidden size={12} strokeWidth={2.5} />
              </span>
              {x}
            </li>
          ))}
        </ul>
        <div className="mt-8 flex flex-col gap-3 sm:flex-row">
          <Link href="/sign-up" className={ctaPrimary + " flex-1"}>
            Start free <ArrowRight aria-hidden size={18} strokeWidth={1.75} />
          </Link>
          <a href={CONTACT_HREF} className={ctaSecondary + " flex-1"}>
            Talk to us
          </a>
        </div>
        <p className="mt-4 text-center text-meta text-fg-2">Need larger files or a team setup? Talk to us.</p>
      </div>
    </Section>
  );
}

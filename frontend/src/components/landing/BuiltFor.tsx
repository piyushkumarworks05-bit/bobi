import { Briefcase, Building2, Calculator, ShoppingBag, Store, Truck } from "lucide-react";
import { FindingLabel } from "@/components/ui/Pill";
import { factDriver, qReturns, qRevenue } from "./data";
import { Section, SectionHead } from "./Section";

const WHO = [
  { icon: ShoppingBag, label: "D2C brands" },
  { icon: Store, label: "Shopify sellers" },
  { icon: Building2, label: "Amazon sellers" },
  { icon: Calculator, label: "Finance teams" },
  { icon: Truck, label: "Operations" },
  { icon: Briefcase, label: "Agencies" },
];

function Chips({ hidden }: { hidden?: boolean }) {
  return (
    <ul className="marquee-track" aria-hidden={hidden || undefined}>
      {WHO.map(({ icon: Icon, label }) => (
        <li
          key={label}
          className="surface inline-flex h-14 shrink-0 items-center gap-3 rounded-full px-6 text-body font-medium text-fg"
        >
          <Icon aria-hidden size={18} strokeWidth={1.5} className="text-fg-2" />
          {label}
        </li>
      ))}
    </ul>
  );
}

export function BuiltFor() {
  return (
    <Section id="built-for" labelledBy="built-for-title">
      <SectionHead
        id="built-for-title"
        eyebrow="Built for"
        title="For people whose numbers end up in decisions."
        lede="If you export orders, sales or payouts and then have to explain them, BOBI is for you."
      />
      <div className="reveal marquee mt-12" role="group" aria-label="Who BOBI is for">
        <Chips />
        <Chips hidden />
      </div>

      <article className="reveal surface mt-10 grid gap-8 rounded-shell p-6 sm:p-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" aria-labelledby="story-title">
        <div>
          <p className="inline-flex h-7 items-center rounded-full px-3 text-meta font-medium text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]">
            Example, built on sample data
          </p>
          <h3 id="story-title" className="mt-5 text-h3 font-semibold text-fg">
            An online store exports a month of orders.
          </h3>
          <p className="mt-4 max-w-[52ch] text-body text-fg-2">
            The export mixes rupees and paise, and returned orders sit next to real sales. A tool that guesses would
            report a revenue figure that looks great and is wrong. BOBI stops and asks first.
          </p>
        </div>
        <ol className="flex flex-col gap-3">
          {[qRevenue, qReturns].map((q, i) => (
            <li key={q.id} className="rounded-[20px] p-4 shadow-[inset_0_0_0_1px_var(--line)]">
              <p className="font-mono text-meta text-fg-2">Asked {i + 1}</p>
              <p className="mt-1 text-ui font-medium text-fg">{q.question}</p>
            </li>
          ))}
          <li className="ink rounded-[20px] p-4">
            <div className="flex items-center gap-3">
              <FindingLabel label={factDriver.label} />
              <span className="text-meta text-on-ink-2">After the answers</span>
            </div>
            <p className="mt-3 text-ui font-medium">{factDriver.title}</p>
          </li>
        </ol>
      </article>
    </Section>
  );
}

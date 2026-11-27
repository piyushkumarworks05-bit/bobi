import { Plus } from "lucide-react";
import { Section, SectionHead } from "./Section";

const ITEMS = [
  {
    q: "What files can I upload?",
    a: "CSV, Excel (.xlsx) and JSON. Export straight from Shopify, Amazon, your accounting tool or a spreadsheet; there's no need to tidy it first.",
  },
  {
    q: "How big can a file be?",
    a: "Up to 25 MB per file during early access. If you need more, talk to us.",
  },
  {
    q: "Is my data safe?",
    a: "Your file is processed only to analyse it for you. The original is never edited, every change is logged and reversible, and the AI that writes explanations sees column names and summaries, not your full data.",
  },
  {
    q: "What if I don't know the answer to a question?",
    a: "Skip it. BOBI carries on, and any result that depends on that question is clearly marked so you know to treat it with care.",
  },
  {
    q: "Does BOBI change my file?",
    a: "No. It works on a verified copy. Your uploaded file stays exactly as it was, and you can see and undo every change made to the copy.",
  },
  {
    q: "Which currencies does it support?",
    a: "INR, USD, EUR and others. The currency is only used to display amounts correctly. BOBI won't convert anything.",
  },
  {
    q: "How is a Fact different from a Hypothesis?",
    a: "A Fact is calculated directly from your rows. A Correlation means two things moved together. A Hypothesis is a possible explanation worth checking. Each one is labelled, so you never mistake a guess for a result.",
  },
];

export function Faq() {
  return (
    <Section id="faq" labelledBy="faq-title">
      <div className="grid gap-12 lg:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)] lg:gap-16">
        <SectionHead id="faq-title" eyebrow="FAQ" title="Questions, answered plainly." />
        <div className="reveal flex flex-col">
          {ITEMS.map((it) => (
            <details key={it.q} className="faq group border-b border-line first:border-t">
              <summary className="flex min-h-16 cursor-pointer list-none items-center justify-between gap-6 py-5 text-body font-medium text-fg">
                {it.q}
                <Plus
                  aria-hidden
                  size={18}
                  strokeWidth={1.75}
                  className="shrink-0 text-fg-2 transition-transform duration-200 group-open:rotate-45"
                />
              </summary>
              <p className="max-w-[64ch] pb-6 text-ui text-fg-2">{it.a}</p>
            </details>
          ))}
        </div>
      </div>
    </Section>
  );
}

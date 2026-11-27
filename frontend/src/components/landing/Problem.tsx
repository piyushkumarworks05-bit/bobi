import { MessageCircleQuestion } from "lucide-react";
import { qBlanks, qReturns, qRevenue } from "./data";
import { Section } from "./Section";
import { ScrubText } from "./ScrubText";

const CASES = [
  { guess: "A blank discount treated as average, so margins are wrong", ask: qBlanks.question },
  { guess: "Paise read as rupees, so revenue is 100× too high", ask: qRevenue.question },
  { guess: "Returns counted as sales", ask: qReturns.question },
];

export function Problem() {
  return (
    <Section id="problem" labelledBy="problem-title">
      <p className="reveal text-meta font-semibold uppercase tracking-[0.12em] text-fg-2">The problem</p>
      <ScrubText
        text="AI analysts guess. Guesses become decisions."
        className="mt-5 max-w-[16ch] text-[44px] font-semibold leading-[1.02] tracking-[-0.035em] text-fg sm:text-[64px] lg:text-[88px]"
      />
      <p className="reveal mt-8 max-w-[58ch] text-[18px] leading-[1.55] text-fg-2">
        Real spreadsheets are full of small traps. A tool that quietly picks an answer for you can be wrong in ways you
        never see, and the chart still looks confident.
      </p>

      <ol className="mt-14 grid gap-4 md:grid-cols-3">
        {CASES.map((c, i) => (
          <li key={c.guess} className="reveal surface flex flex-col rounded-card p-6" style={{ ["--i" as string]: i }}>
            <span className="font-mono text-meta text-fg-3 tabular-nums">0{i + 1}</span>
            <p className="mt-6 text-h4 font-semibold text-fg">{c.guess}</p>
            <div className="mt-auto pt-8">
              <div className="rounded-[18px] bg-[color-mix(in_srgb,var(--text)_4%,transparent)] p-4">
                <p className="flex items-center gap-2 text-meta font-semibold text-fg">
                  <MessageCircleQuestion aria-hidden size={14} strokeWidth={1.75} />
                  BOBI asks instead
                </p>
                <p className="mt-2 text-ui text-fg-2">{c.ask}</p>
              </div>
            </div>
          </li>
        ))}
      </ol>
    </Section>
  );
}

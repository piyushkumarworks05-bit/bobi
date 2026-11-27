import Link from "next/link";
import { ArrowDown, ArrowRight, ShieldCheck } from "lucide-react";
import { ChangeChip, FindingLabel, SeverityDot } from "@/components/ui/Pill";
import { factDriver, kpiMonth, kpiTotal, qRevenue, questionCount } from "./data";
import { HeroPanels } from "./HeroPanels";
import { HeroScene } from "./HeroScene";
import { Spark } from "./Spark";

function QuestionPanel() {
  const cells = qRevenue.preview?.rows.slice(0, 2) ?? [];
  return (
    <div className="liquid w-[320px] rounded-card p-5">
      <div className="flex items-center justify-between gap-3">
        <span className="text-meta font-medium text-fg-2 tabular-nums">Question 1 of {questionCount}</span>
        <SeverityDot severity={qRevenue.severity} withLabel />
      </div>
      <p className="mt-3 text-[17px] font-semibold leading-snug tracking-[-0.01em] text-fg">
        12 revenue values look 100× too big. Paise instead of rupees?
      </p>
      <div className="mt-4 overflow-hidden rounded-[14px] bg-surface shadow-[inset_0_0_0_1px_var(--line)]">
        {cells.map((r) => (
          <div key={r.row_id} className="flex items-center justify-between border-b border-line px-3 py-2 font-mono text-meta last:border-0">
            <span className="text-fg-2">{r.cells[0]}</span>
            <span className="cell-flag -my-2 px-2 py-2 font-medium text-fg">{r.cells[2]}</span>
          </div>
        ))}
      </div>
      <div className="mt-4 flex gap-2">
        <span className="inline-flex h-9 flex-1 items-center justify-center rounded-full bg-ink text-meta font-semibold text-on-ink">
          Divide by 100
        </span>
        <span className="inline-flex h-9 flex-1 items-center justify-center rounded-full bg-surface text-meta font-semibold text-fg shadow-[inset_0_0_0_1px_var(--line)]">
          Keep as they are
        </span>
      </div>
    </div>
  );
}

function KpiPanel() {
  return (
    <div className="liquid w-[268px] rounded-card p-5">
      <p className="text-ui font-medium text-fg-2">{kpiTotal.label}</p>
      <p className="mt-1 font-display text-h3 font-semibold tabular-nums text-fg">{kpiTotal.value}</p>
      <Spark values={kpiTotal.trend} label={`${kpiTotal.label} trend`} className="mt-3 h-11" />
      <p className="mt-3 flex flex-wrap items-center gap-2 text-meta text-fg-2">
        <ChangeChip change={kpiMonth.change} />
        {kpiMonth.label} {kpiMonth.note}
      </p>
    </div>
  );
}

function FactPanel() {
  return (
    <div className="liquid w-[300px] rounded-card p-5">
      <FindingLabel label={factDriver.label} id="hero-fact" />
      <p className="mt-3 text-ui font-semibold leading-snug text-fg">{factDriver.title}</p>
      <p className="mt-2 text-meta text-fg-2">{factDriver.detail}</p>
      <p className="mt-3 inline-flex items-center gap-1 text-meta font-semibold text-fg">
        Traced to its rows <ArrowRight aria-hidden size={13} strokeWidth={2} />
      </p>
    </div>
  );
}

export function Hero() {
  return (
    <section aria-labelledby="hero-title" className="relative isolate overflow-hidden">
      <div className="mx-auto grid min-h-[100svh] max-w-[1200px] grid-rows-[1fr_auto] px-5 pb-8 pt-28 sm:px-8 lg:pt-32">
        <div className="grid items-center gap-12 lg:grid-cols-[minmax(0,1.02fr)_minmax(0,1fr)] lg:gap-6">
          <div className="relative z-10 max-w-[620px]">
            <p className="glass inline-flex min-h-9 items-center gap-2 rounded-full py-1.5 pl-1.5 pr-4 text-meta font-medium leading-tight text-fg">
              <span className="inline-flex h-6 shrink-0 items-center whitespace-nowrap rounded-full bg-ink px-2.5 text-[11px] font-semibold text-on-ink">
                Early access
              </span>
              The AI analyst that asks before it assumes
            </p>
            <h1
              id="hero-title"
              className="mt-6 text-[44px] font-semibold leading-[1.02] tracking-[-0.035em] text-fg sm:text-h1 lg:text-display"
            >
              Your data has mistakes. Most AI tools hide them.
            </h1>
            <p className="mt-6 max-w-[54ch] text-[18px] leading-[1.55] text-fg-2">
              Upload a spreadsheet. BOBI finds what doesn&apos;t add up, asks you in plain language, then explains
              what&apos;s really happening in your business, with every number traced to its rows.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              <Link
                href="/sign-up"
                className="inline-flex h-13 items-center gap-2 rounded-full bg-ink px-6 text-body font-medium text-on-ink shadow-[0_12px_32px_-14px_rgba(0,0,0,0.55)] transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97]"
              >
                Start free, no card <ArrowRight aria-hidden size={18} strokeWidth={1.75} />
              </Link>
              <a
                href="#demo"
                className="glass inline-flex h-13 items-center gap-2 rounded-full px-6 text-body font-medium text-fg transition-[background-color,transform] duration-[160ms] hover:bg-surface active:scale-[0.97]"
              >
                See a 60-second demo
              </a>
            </div>
          </div>

          {/* The shape and its floating panels. Panels are real UI built from the sample project. */}
          <div className="relative h-[440px] sm:h-[520px] lg:h-[600px]">
            <HeroScene />
            <HeroPanels
              panels={[
                { node: <QuestionPanel />, className: "left-0 top-[4%] sm:left-[2%] lg:left-[1%]", depth: 1 },
                { node: <KpiPanel />, className: "right-0 top-[36%] sm:right-[2%] lg:-right-[2%]", depth: 0.6 },
                { node: <FactPanel />, className: "bottom-[1%] left-[6%] max-sm:hidden lg:-left-[1%]", depth: 0.8 },
              ]}
            />
          </div>
        </div>

        <div className="mt-10 flex flex-wrap items-center justify-between gap-4 border-t border-line pt-5">
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-ui text-fg-2">
            <ShieldCheck aria-hidden size={16} strokeWidth={1.6} className="text-fg" />
            <span className="font-medium text-fg">CSV · Excel · JSON</span>
            <span aria-hidden className="text-fg-3">·</span>
            Your original file is never changed
          </p>
          <a href="#problem" className="hidden items-center gap-2 text-meta font-medium text-fg-2 hover:text-fg sm:inline-flex">
            Scroll <ArrowDown aria-hidden size={14} strokeWidth={1.75} />
          </a>
        </div>
      </div>
    </section>
  );
}

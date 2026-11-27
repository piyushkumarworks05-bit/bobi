import type { ReactNode } from "react";
import {
  BarChart3,
  FileText,
  GitCompareArrows,
  History,
  LayoutDashboard,
  MessageCircleQuestion,
  MessagesSquare,
  Undo2,
} from "lucide-react";
import { FindingLabel } from "@/components/ui/Pill";
import { cn } from "@/lib/cn";
import { autoChanges, factDriver, qCurrency, qReturns, rankedFindings, revenueByCategory, revenueByMonth } from "./data";
import { MiniBars, Spark } from "./Spark";
import { Section, SectionHead } from "./Section";

function Tile({
  icon,
  title,
  body,
  soon,
  className,
  children,
  i,
}: {
  icon: ReactNode;
  title: string;
  body: string;
  soon?: boolean;
  className?: string;
  children?: ReactNode;
  i: number;
}) {
  return (
    <li
      className={cn(
        "reveal flex flex-col overflow-hidden rounded-card p-6",
        soon ? "shadow-[inset_0_0_0_1px_var(--line)]" : "surface",
        className,
      )}
      style={{ ["--i" as string]: i }}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="inline-flex size-9 items-center justify-center rounded-[12px] bg-[color-mix(in_srgb,var(--text)_6%,transparent)] text-fg">
          {icon}
        </span>
        {soon && (
          <span className="inline-flex h-7 items-center rounded-full px-3 text-meta font-medium text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]">
            Coming soon
          </span>
        )}
      </div>
      <h3 className="mt-5 text-h4 font-semibold text-fg">{title}</h3>
      <p className="mt-2 max-w-[48ch] text-ui text-fg-2">{body}</p>
      {children && <div className="mt-6 flex-1">{children}</div>}
    </li>
  );
}

const ic = { size: 17, strokeWidth: 1.6, "aria-hidden": true } as const;
const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)", "var(--series-5)", "var(--series-6)"];

export function Bento() {
  return (
    <Section id="features" labelledBy="features-title">
      <SectionHead
        id="features-title"
        eyebrow="What you get"
        title="Everything after the questions is built on data you agreed to."
      />
      <ul className="mt-12 grid gap-4 md:grid-cols-6">
        <Tile
          i={0}
          className="md:col-span-3 md:row-span-2"
          icon={<MessageCircleQuestion {...ic} />}
          title="Question cards"
          body="Plain questions about the things only you can know, each with the rows behind it and a recommended answer."
        >
          <div className="flex flex-col gap-3">
            {[qCurrency, qReturns].map((q, n) => (
              <div key={q.id} className="rounded-[20px] p-4 shadow-[inset_0_0_0_1px_var(--line)]">
                <p className="text-meta text-fg-2">Question {n + 1}</p>
                <p className="mt-1 text-ui font-semibold text-fg">{q.title}</p>
                <p className="mt-1 text-meta text-fg-2">{q.why}</p>
                <ul className="mt-4 flex flex-wrap gap-2">
                  {q.options.map((o) => (
                    <li
                      key={o.id}
                      className={cn(
                        "inline-flex min-h-9 items-center gap-2 rounded-full px-4 py-1.5 text-meta font-medium",
                        o.id === q.recommended_option ? "bg-ink text-on-ink" : "text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]",
                      )}
                    >
                      {o.label}
                      {o.id === q.recommended_option && <span className="text-on-ink-2">Recommended</span>}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
        </Tile>
        <Tile
          i={1}
          className="md:col-span-3"
          icon={<History {...ic} />}
          title="Verified dataset with change history"
          body="Every fix is written down in plain words, and you can undo it."
        >
          <ul className="flex flex-col gap-2">
            {autoChanges.slice(0, 3).map((c) => (
              <li key={c.id} className="flex items-center justify-between gap-3 rounded-[14px] px-3 py-2.5 shadow-[inset_0_0_0_1px_var(--line)]">
                <span className="min-w-0 truncate text-meta text-fg">{c.text}</span>
                {c.undoable && (
                  <span className="inline-flex shrink-0 items-center gap-1 text-meta font-medium text-fg-2">
                    <Undo2 aria-hidden size={13} strokeWidth={1.75} /> Undo
                  </span>
                )}
              </li>
            ))}
          </ul>
        </Tile>
        <Tile
          i={2}
          className="md:col-span-3"
          icon={<BarChart3 {...ic} />}
          title="Insights ranked by money at stake"
          body="The biggest swings come first, so you read what matters before what's merely interesting."
        >
          <ol className="flex flex-col gap-2.5">
            {rankedFindings.slice(0, 3).map((f) => (
              <li key={f.id} className="flex items-center justify-between gap-3 text-meta">
                <span className="min-w-0 truncate text-fg">{f.title}</span>
                <span className="shrink-0 font-semibold tabular-nums text-fg">{f.impact}</span>
              </li>
            ))}
          </ol>
        </Tile>
        <Tile
          i={3}
          className="md:col-span-3"
          icon={<GitCompareArrows {...ic} />}
          title={"“Why did it change?”"}
          body="Each move broken down into what drove it, and how sure BOBI is."
        >
          <FindingLabel label={factDriver.label} />
          <p className="mt-3 text-ui font-medium text-fg">{factDriver.title}</p>
          <p className="mt-1 text-meta text-fg-2">{factDriver.detail}</p>
        </Tile>
        <Tile
          i={4}
          className="md:col-span-3"
          icon={<LayoutDashboard {...ic} />}
          title="Dashboards"
          body="Charts built from the verified data, ready to share."
        >
          <div className="grid grid-cols-2 gap-4">
            <Spark values={revenueByMonth.series[0].values} label={revenueByMonth.title} className="h-16 w-full" />
            <MiniBars values={revenueByCategory.series[0].values} label={revenueByCategory.title} className="h-16" colors={SERIES} />
          </div>
        </Tile>
        <Tile
          i={5}
          className="md:col-span-3"
          icon={<MessagesSquare {...ic} />}
          title="Ask your data"
          body="Type a question in plain words and get an answer traced to its rows."
          soon
        />
        <Tile
          i={6}
          className="md:col-span-3"
          icon={<FileText {...ic} />}
          title="Reports"
          body="A written summary of what changed and why, for the people who need it."
          soon
        />
      </ul>
    </Section>
  );
}

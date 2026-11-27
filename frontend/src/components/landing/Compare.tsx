import { Check, Minus, X } from "lucide-react";
import { Section, SectionHead } from "./Section";

type Mark = "yes" | "partly" | "no";
const ROWS: { label: string; cells: [Mark, string][] }[] = [
  {
    label: "Asks before changing your data",
    cells: [
      ["yes", "Every unclear case becomes a plain question"],
      ["no", "Usually decides for you, out of sight"],
      ["partly", "Only if you happen to notice"],
    ],
  },
  {
    label: "Keeps your original file",
    cells: [
      ["yes", "Always. Work happens on a verified copy"],
      ["partly", "Depends on the tool"],
      ["partly", "Only if you saved a copy first"],
    ],
  },
  {
    label: "Labels fact vs hypothesis",
    cells: [
      ["yes", "Every finding is labelled Fact, Correlation or Hypothesis"],
      ["no", "Rarely; everything sounds equally sure"],
      ["no", "Up to you"],
    ],
  },
  {
    label: "Traces numbers to rows",
    cells: [
      ["yes", "One click from a figure to the rows behind it"],
      ["partly", "Sometimes, as generated code"],
      ["partly", "By hand, with formulas"],
    ],
  },
  {
    label: "Time to first insight",
    cells: [
      ["yes", "A few questions, then answers"],
      ["partly", "Fast, but unchecked"],
      ["no", "Hours of cleaning first"],
    ],
  },
];
const COLS = ["BOBI", "Typical AI analysts", "Doing it in spreadsheets"];

function MarkIcon({ mark }: { mark: Mark }) {
  const Icon = mark === "yes" ? Check : mark === "no" ? X : Minus;
  const label = mark === "yes" ? "Yes" : mark === "no" ? "No" : "Partly";
  return (
    <span
      className={
        mark === "yes"
          ? "inline-flex size-6 shrink-0 items-center justify-center rounded-full bg-ink text-on-ink"
          : "inline-flex size-6 shrink-0 items-center justify-center rounded-full text-fg-2 shadow-[inset_0_0_0_1px_var(--line)]"
      }
    >
      <Icon aria-hidden size={13} strokeWidth={2.25} />
      <span className="sr-only">{label}:</span>
    </span>
  );
}

const hi = "bg-[color-mix(in_srgb,var(--text)_5%,transparent)]";

export function Compare() {
  return (
    <Section id="different" labelledBy="different-title">
      <SectionHead
        id="different-title"
        eyebrow="Why it's different"
        title="Other tools answer fast. BOBI checks first."
        lede="A quick answer built on a wrong assumption costs more than a slow one. Here is where the approaches differ."
      />
      <div
        className="reveal surface mt-12 overflow-x-auto rounded-shell p-2 sm:p-3"
        tabIndex={0}
        role="region"
        aria-label="Comparison table. Scrolls sideways on small screens."
      >
        <table className="w-full min-w-[720px] border-separate border-spacing-0 text-left">
          <caption className="sr-only">How BOBI compares with typical AI analysts and spreadsheets</caption>
          <thead>
            <tr>
              <th scope="col" className="w-[24%] p-4">
                <span className="sr-only">Feature</span>
              </th>
              {COLS.map((c, i) => (
                <th
                  key={c}
                  scope="col"
                  className={i === 0 ? `rounded-t-[20px] ${hi} p-4 text-ui font-semibold text-fg` : "p-4 text-ui font-semibold text-fg-2"}
                >
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ROWS.map((r, ri) => (
              <tr key={r.label}>
                <th scope="row" className="border-t border-line p-4 align-top text-ui font-medium text-fg">
                  {r.label}
                </th>
                {r.cells.map(([mark, text], ci) => (
                  <td
                    key={ci}
                    className={
                      "border-t border-line p-4 align-top" +
                      (ci === 0 ? ` ${hi}${ri === ROWS.length - 1 ? " rounded-b-[20px]" : ""}` : "")
                    }
                  >
                    <span className="flex items-start gap-3">
                      <MarkIcon mark={mark} />
                      <span className={ci === 0 ? "text-ui text-fg" : "text-ui text-fg-2"}>{text}</span>
                    </span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="reveal mt-4 text-meta text-fg-2">General approaches, not a review of any named product.</p>
    </Section>
  );
}

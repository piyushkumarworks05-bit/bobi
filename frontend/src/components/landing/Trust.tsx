import { Eye, FileLock2, History, ShieldCheck } from "lucide-react";
import { Section, SectionHead } from "./Section";

const POINTS = [
  {
    icon: ShieldCheck,
    title: "Processed for analysis only",
    body: "Your file is used to answer your questions. It isn't used for anything else.",
  },
  {
    icon: FileLock2,
    title: "Your original is never edited",
    body: "BOBI works on a verified copy. The file you uploaded stays exactly as it was.",
  },
  {
    icon: History,
    title: "Every change is logged and reversible",
    body: "Each fix and each answer you gave is written down in plain words, and you can undo it.",
  },
  {
    icon: Eye,
    title: "The AI sees summaries, not your rows",
    body: "To write explanations, the AI is shown column names and summaries, not your full data.",
  },
];

export function Trust() {
  return (
    <Section id="security" labelledBy="security-title">
      <div className="grid gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:gap-16">
        <SectionHead
          id="security-title"
          eyebrow="Security"
          title="Your data stays yours, and so does the file."
          lede="Trust comes from knowing exactly what happens to your data. Here is all of it."
        />
        <ul className="grid gap-4 sm:grid-cols-2">
          {POINTS.map(({ icon: Icon, title, body }, i) => (
            <li key={title} className="reveal surface rounded-card p-6" style={{ ["--i" as string]: i }}>
              <span className="inline-flex size-10 items-center justify-center rounded-full bg-ink text-on-ink">
                <Icon aria-hidden size={18} strokeWidth={1.6} />
              </span>
              <h3 className="mt-5 text-h4 font-semibold text-fg">{title}</h3>
              <p className="mt-2 text-ui text-fg-2">{body}</p>
            </li>
          ))}
        </ul>
      </div>
    </Section>
  );
}

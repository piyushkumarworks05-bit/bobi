/**
 * Landing content built from the real engine output in src/mocks/api-responses.json.
 * Imported by server components only, so the JSON never ships to the browser; client islands
 * receive just the slices they need as props. Strings are passed through untouched.
 */
import mock from "@/mocks/api-responses.json";
import type { Change, Chart, Finding, Insights, Kpi, Question, QuestionList, Status } from "@/lib/api";

const m = mock as unknown as Record<string, unknown>;

const questionList = m["GET /projects/{id}/questions"] as QuestionList;
const insights = m["GET /projects/{id}/insights"] as Insights;
const dashboard = m["GET /projects/{id}/dashboard"] as { charts: Chart[] };
const changes = (m["GET /projects/{id}/changes"] as { changes: Change[] }).changes;
const statusReady = m["GET /projects/{id}/status (ready)"] as Status;
const evidence = m["GET /projects/{id}/evidence/{id}"] as { columns: string[]; rows: string[][]; note: string };

const byTitle = (needle: string) => {
  const q = questionList.questions.find((x) => x.title.includes(needle));
  if (!q) throw new Error(`Mock question not found: ${needle}`);
  return q;
};
const kpi = (label: string) => {
  const k = insights.kpis.find((x) => x.label === label);
  if (!k) throw new Error(`Mock KPI not found: ${label}`);
  return k;
};
const finding = (id: string) => {
  const f = insights.findings.find((x) => x.id === id);
  if (!f) throw new Error(`Mock finding not found: ${id}`);
  return f;
};
const chart = (id: string) => {
  const c = dashboard.charts.find((x) => x.id === id);
  if (!c) throw new Error(`Mock chart not found: ${id}`);
  return c;
};

export const qRevenue = byTitle("Unusually large values in 'revenue'");
export const qDuplicates = byTitle("Some rows appear twice");
export const qBlanks = byTitle("Blank values in 'discount_pct'");
export const qCurrency = byTitle("Which currency");
export const qReturns = byTitle("cancelled or returned");

export const kpiTotal = kpi("Total revenue");
export const kpiMonth = kpi("Revenue (Sep 2026)");
export const kpiOrders = kpi("Orders (Sep 2026)");

export const factDriver = finding("f_driver");
export const factMove = finding("f_move");
export const hypothesis = finding("f_hypothesis");
/** Findings that carry a money figure, in the order the engine ranked them. */
export const rankedFindings: Finding[] = insights.findings.filter((f) => f.impact);

export const revenueByMonth = chart("ch_rev");
export const revenueByCategory = chart("ch_c0005");

export const autoChanges = changes;
export const evidenceSample = evidence;
export const insightWarnings = insights.warnings;
export const questionCount = questionList.total;
/** "Read ecommerce_orders.csv: 2,427 rows, 12 columns" */
export const readLine = statusReady.log.find((l) => l.startsWith("Read ")) ?? "";

/** One demo step: a real question and the KPI it unlocks once answered. */
export type DemoStep = {
  question: Question;
  kpi: Kpi;
  /** Engine text shown when the sample's own answer is picked. */
  note?: string;
};

export const demoSteps: DemoStep[] = [
  { question: qRevenue, kpi: kpiTotal },
  { question: qDuplicates, kpi: kpiOrders },
  { question: qReturns, kpi: kpiMonth, note: insights.warnings.find((w) => w.includes("excluded")) },
];

/** Real questions for the rotating card on /sign-in and /sign-up. Engine strings, untouched. */
export type AuthQuestion = Pick<Question, "id" | "question" | "why" | "severity" | "recommended_option"> & {
  n: number;
  options: { id: string; label: string }[];
};
export const authQuestions: AuthQuestion[] = [qReturns, qDuplicates, qBlanks, qRevenue].map((q) => ({
  id: q.id,
  n: questionList.questions.indexOf(q) + 1,
  question: q.question,
  why: q.why,
  severity: q.severity,
  recommended_option: q.recommended_option,
  options: q.options.map((o) => ({ id: o.id, label: o.label })),
}));

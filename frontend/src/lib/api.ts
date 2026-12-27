/**
 * Every call to the engine lives here. With USE_MOCK (the default) each function answers from
 * src/mocks/api-responses.json, which is real engine output: fields are never renamed, and
 * answer / undo / confirm update an in-memory copy so the flow behaves like the real thing.
 *
 * Business numbers arrive as display strings ("₹1.24 Cr", "+3.4%") and are shown as-is.
 * Only chart arrays (series.values, trend) are raw numbers, for plotting.
 */
import { HOSTED, API_BASE_URL, USE_MOCK } from "@/config";
import mockData from "@/mocks/api-responses.json";

/* ------------------------------------------------------------------ types */

import { hasDemoCookie, getAuthToken } from "./auth";
import type { Stage } from "./stage";
export type { Stage };

export type Status = {
  stage: Stage;
  progress: number;
  message: string;
  log: string[];
  error: string | null;
};

export type Monitor = {background?:boolean;id:string;name:string;ready:boolean;notice:string;snapshot?:string;due:number};
export type ProjectSummary = {
  project_id: string;
  name: string;
  stage: Stage;
  updated_at: string;
  rows: number;
  questions_open: number;
  filename: string;
};

export type Change = { id: string; text: string; undoable: boolean };

export type Severity = "high" | "medium" | "low";

export type Preview = {
  columns: string[];
  rows: { row_id: string; cells: string[] }[];
  highlight: { row_id: string; column: string }[];
  more_rows: number;
};

export type Option = { id: string; label: string; effect: string };

export type Answer = { option_id: string | null; skipped: boolean; via_similar: boolean };

export type Question = {
  id: string;
  title: string;
  question: string;
  why: string;
  severity: Severity;
  required?: boolean;
  similar_count: number;
  preview: Preview | null;
  options: Option[];
  recommended_option: string | null;
  answer: Answer | null;
};

export type QuestionList = { total: number; answered: number; questions: Question[] };

export type Kpi = { label: string; value: string; change: string | null; trend: number[]; note: string };

export type FindingLabel = "fact" | "correlation" | "hypothesis";

export type Finding = {
  id: string;
  title: string;
  detail: string;
  impact: string | null;
  label: FindingLabel;
  evidence_url: string;
};

export type Insights = {
  recommendations?: string[]; objective?: string; skipped?: string[]; source?: string; version?: string;
  summary: string;
  warnings: string[];
  kpis: Kpi[];
  definitions: Record<string, string>;
  findings: Finding[];
};

export type Chart = {
  id: string;
  title: string;
  type: "line" | "bar";
  x: string[];
  /** `values` are for plotting; `labels` are the matching display strings. */
  series: { name: string; values: number[]; labels?: string[] }[];
  /** Value-axis tick positions with display labels. */
  y_ticks?: { value: number; label: string }[];
};

export type Dashboard = { charts: Chart[]; version?:string; columns?:{id:string;name:string}[]; views?:Record<string,Record<string,string>> };

export type Evidence = { columns: string[]; rows: string[][]; note: string };

export type Draft={sql:string;explanation:string;plan:string[]};
export type SqlLibrary = {history:string[]; saved:string[]};
export type SqlResult = SqlLibrary & {columns: string[]; rows: string[][]; truncated: boolean};
export type ChatReply = {
  plan_id?: string; plan?: Record<string, unknown>;
  text: string;
  table: { columns: string[]; rows: string[][] } | null;
  chart: Chart | null;
  label: FindingLabel | null;
  evidence_url: string | null;
};

export type NewProject = { name: string; business_type: string; goal: string };

/** Thrown for every failed call. `message` is the engine's own `error` text, shown as-is. */
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/* --------------------------------------------------------------- real HTTP */

const REVIEW_HEADER = { "X-Review-Intent": "local-review" } as const;

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);
  if (method === "POST") headers.set("X-Review-Intent", REVIEW_HEADER["X-Review-Intent"]);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  // BUILD_PROMPT.md §4: the session token rides on every call. The backend checks it from Phase 5.
  const token = await getAuthToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}/api/v1${path}`, { ...init, method, headers });
  } catch {
    throw new ApiError("Can't reach the engine. Check that the backend is running.", 0);
  }

  if (res.ok && path.includes("/report/")) return await res.blob() as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const message =
      body && typeof body.error === "string" ? body.error : "Something went wrong. Please try again.";
    throw new ApiError(message, res.status);
  }
  return body as T;
}

const json = (data: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(data) });

/* --------------------------------------------------------------- mock mode */

type MockFile = typeof mockData;
const clone = <T,>(v: T): T => JSON.parse(JSON.stringify(v));

type MockStore = {
  stage: Stage;
  questions: QuestionList;
  changes: Change[];
};

function freshStore(stage: Stage = "needs_answers"): MockStore {
  const data = mockData as unknown as MockFile;
  return {
    stage,
    questions: clone(data["GET /projects/{id}/questions"]) as QuestionList,
    changes: clone(data["GET /projects/{id}/changes"].changes) as Change[],
  };
}

let store = freshStore();
const deletedIds = new Set<string>();

const MOCK = mockData as unknown as Record<string, unknown>;
const pick = <T,>(key: string): T => clone(MOCK[key]) as T;
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const mockDelay = () => wait(250 + Math.random() * 200);

function notReady(): never {
  throw new ApiError("Your analysis isn't ready yet. Answer the open questions and confirm first.", 409);
}

const mock = {
  async health() {
    await mockDelay();
    return { status: "ok" };
  },

  async listProjects(): Promise<{ projects: ProjectSummary[] }> {
    await mockDelay();
    const list = pick<{ projects: ProjectSummary[] }>("GET /projects");
    const open = store.questions.questions.filter((q) => !q.answer).length;
    list.projects = list.projects.filter((p) => !deletedIds.has(p.project_id)).map((p) => ({
      ...p,
      stage: store.stage,
      questions_open: store.stage === "needs_answers" ? open : 0,
    }));
    return list;
  },

  async createProject(_body: NewProject): Promise<{ project_id: string }> {
    await mockDelay();
    store = freshStore("empty");
    return pick("POST /projects");
  },

  async deleteProject(id: string): Promise<{ deleted: boolean }> {
    await mockDelay();
    deletedIds.add(id);
    return { deleted: true };
  },

  async sources():Promise<{sources:string[]}> { return {sources:[]}; },
  async importSource(_id:string,_body:object):Promise<{status:Stage;error?:string}> {throw new Error("Use a signed-in project.");},
  async uploadFile(_id: string, _file: File): Promise<{ file_id: string; status: Stage; error?: string }> {
    store.stage = "checking";
    await wait(1800);
    store.stage = "needs_answers";
    return pick("POST /projects/{id}/files");
  },

  async getStatus(_id: string): Promise<Status> {
    await mockDelay();
    switch (store.stage) {
      case "checking":
      case "applying":
      case "analysing":
        // One recorded in-progress example; keep the store's real stage so the steps line up.
        return { ...pick<Status>("status example (checking)"), stage: store.stage };
      case "needs_answers":
        return pick("GET /projects/{id}/status (needs_answers)");
      case "ready":
        return pick("GET /projects/{id}/status (ready)");
      case "failed":
        return pick("status example (failed)");
      default:
        return { stage: "empty", progress: 0, message: "", log: [], error: null };
    }
  },

  async getQuestions(_id: string): Promise<QuestionList> {
    await mockDelay();
    const q = clone(store.questions);
    q.answered = q.questions.filter((x) => x.answer).length;
    return q;
  },

  async answerQuestion(
    _id: string,
    qid: string,
    body: { option_id: string | null; apply_to_similar: boolean },
  ): Promise<Question> {
    await mockDelay();
    if (store.stage !== "needs_answers") throw new ApiError("These questions are already confirmed.", 409);
    const q = store.questions.questions.find((x) => x.id === qid);
    if (!q) throw new ApiError("Question not found.", 404);
    if (body.option_id !== null && !q.options.some((o) => o.id === body.option_id)) {
      throw new ApiError("That answer isn't one of the options.", 422);
    }
    q.answer = {
      option_id: body.option_id,
      skipped: body.option_id === null,
      via_similar: body.apply_to_similar && q.similar_count > 0,
    };
    return clone(q);
  },

  async confirm(_id: string): Promise<{ status: Stage }> {
    store.stage = "analysing";
    await wait(1200);
    store.stage = "ready";
    return pick("POST /projects/{id}/confirm");
  },

  async getChanges(_id: string): Promise<{ changes: Change[] }> {
    await mockDelay();
    return { changes: clone(store.changes) };
  },

  async undoChange(_id: string, changeId: string): Promise<{ changes: Change[] }> {
    await mockDelay();
    if (store.stage === "ready") throw new ApiError("Changes can't be undone after you confirm.", 409);
    const c = store.changes.find((x) => x.id === changeId);
    if (!c || !c.undoable) throw new ApiError("This change can't be undone.", 409);
    store.changes = store.changes.filter((x) => x.id !== changeId);
    return { changes: clone(store.changes) };
  },

  async getInsights(_id: string): Promise<Insights> {
    await mockDelay();
    if (store.stage !== "ready") notReady();
    return pick("GET /projects/{id}/insights");
  },

  async getDashboard(_id: string): Promise<Dashboard> {
    await mockDelay();
    if (store.stage !== "ready") notReady();
    return pick("GET /projects/{id}/dashboard");
  },

  async getEvidence(_url: string): Promise<Evidence> {
    await mockDelay();
    if (store.stage !== "ready") notReady();
    return pick("GET /projects/{id}/evidence/{id}");
  },

  async chatSuggestions(_id: string): Promise<{ suggestions: string[] }> {
    await mockDelay();
    if (store.stage !== "ready") notReady();
    return pick("GET /projects/{id}/chat/suggestions");
  },

  async monitors():Promise<{items:Monitor[]}>{return {items:[]};},
  async monitor(_id:string,_action:string){return {updated:false};},
  async identity():Promise<{owner:string}> {throw new Error("Sign in to review a briefing.");},
  async review<T>(_action:string,_body:object):Promise<T>{throw new Error("Sign in to review a briefing.");},
  async studio<T>(_id:string, _action:string, _body:object):Promise<T> { throw new Error("Use a saved project."); },
  async briefingPdf(_id:string,_kind="pdf"):Promise<Blob> { throw new Error("Use a saved project."); },
  async draft(_id:string,_body:object):Promise<Draft>{throw new Error("Sign in for SQL help.");},
  async saveQuery(_id:string,_sql:string,_save:boolean):Promise<{saved:string[]}> {throw new Error("Use a saved project.");},
  async sqlSchema(_id: string): Promise<SqlLibrary & {columns: string[]; count: number}> { throw new Error("Sign in and upload a file to run SQL."); },
  async runSql(_id: string, _sql: string, _lookup=""): Promise<SqlResult> { throw new Error("SQL requires a saved project."); },
  async report(_id: string, _kind: "pdf" | "pptx"): Promise<Blob> { throw new Error("Reports require a saved project"); },
  async decidePlan(_id: string, _plan: string, _approve: boolean): Promise<ChatReply> { throw new Error("Demo plans are unavailable"); },
  async chat(_id: string, _message: string): Promise<ChatReply> {
    await wait(600);
    if (store.stage !== "ready") notReady();
    return pick("POST /projects/{id}/chat");
  },
};

/* ------------------------------------------------------------- public API */

export const api = USE_MOCK || (HOSTED && hasDemoCookie())
  ? mock
  : {
      health: () => request<{ status: string }>("/health"),
      listProjects: () => request<{ projects: ProjectSummary[] }>("/projects"),
      createProject: (body: NewProject) => request<{ project_id: string }>("/projects", json(body)),
      /** Deletes the project for good: its file, every version, answers, insights and Ask history. */
      deleteProject: (id: string) => request<{ deleted: boolean }>(`/projects/${id}`, { method: "DELETE" }),
      sources: () => request<{sources:string[]}>("/projects/sources/catalog"),
      importSource: (id:string,body:object) => request<{status:Stage;error?:string}>(`/projects/${id}/source`,json(body)),
      uploadFile: (id: string, file: File, options = "") => {
        const form = new FormData();
        form.append("file", file);
        return request<{ file_id: string; status: Stage; error?: string }>(`/projects/${id}/files${options}`, {
          method: "POST",
          body: form,
        });
      },
      getStatus: (id: string) => request<Status>(`/projects/${id}/status`),
      getQuestions: (id: string) => request<QuestionList>(`/projects/${id}/questions`),
      answerQuestion: (id: string, qid: string, body: { option_id: string | null; apply_to_similar: boolean }) =>
        request<Question>(`/projects/${id}/questions/${qid}/answer`, json(body)),
      confirm: (id: string) => request<{ status: Stage }>(`/projects/${id}/confirm`, { method: "POST" }),
      getChanges: (id: string) => request<{ changes: Change[] }>(`/projects/${id}/changes`),
      undoChange: (id: string, changeId: string) =>
        request<{ changes: Change[] }>(`/projects/${id}/changes/${changeId}/undo`, { method: "POST" }),
      getInsights: (id: string) => request<Insights>(`/projects/${id}/insights`),
      getDashboard: (id: string) => request<Dashboard>(`/projects/${id}/dashboard`),
      /** `url` is a finding's evidence_url, e.g. "/api/v1/projects/{id}/evidence/{fid}". */
      getEvidence: (url: string) => request<Evidence>(url.replace(/^\/api\/v1/, "")),
      /** Starter questions built from the project's own columns. */
      chatSuggestions: (id: string) => request<{ suggestions: string[] }>(`/projects/${id}/chat/suggestions`),
      monitors:()=>request<{items:Monitor[]}>("/projects/monitor/status/all"),
      monitor:(id:string,action:string)=>request<{updated:boolean}>(`/projects/${id}/monitor`,json({action})),
      identity:()=>request<{owner:string}>("/projects/reviews/identity/me"),
      review:<T>(action:string,body:object)=>request<T>(`/projects/reviews/files/${action}`,json(body)),
      studio: <T>(id:string, action:string, body:object) => request<T>(`/projects/${id}/studio/${action}`, json(body)),
      briefingPdf: (id:string,kind="pdf") => request<Blob>(`/projects/${id}/studio/report/${kind}`),
      draft:(id:string,body:object)=>request<Draft>(`/projects/${id}/sql/chat`,json(body)),
      saveQuery: (id:string,sql:string,save:boolean) => request<{saved:string[]}>(`/projects/${id}/queries`,json({sql,save})),
      sqlSchema: (id: string) => request<SqlLibrary & {columns: string[]; count: number}>(`/projects/${id}/sql`),
      runSql: (id: string, sql: string, lookup="") => request<SqlResult>(`/projects/${id}/sql`, json({sql,lookup})),
      report: (id: string, kind: "pdf" | "pptx",brand="",accent="11695E") => request<Blob>(`/projects/${id}/report/${kind}?${new URLSearchParams({brand,accent})}`),
      decidePlan: (id: string, plan_id: string, approve: boolean) => request<ChatReply>(`/projects/${id}/decision`, json({plan_id, approve})),
      chat: (id: string, message: string) => request<ChatReply>(`/projects/${id}/chat`, json({ message })),
    };

/** Mock mode only: start the demo again from a given stage. */
export function resetMock(stage: Stage = "needs_answers") {
  if (USE_MOCK) store = freshStore(stage);
}

export { STAGE_LABEL } from "./stage";

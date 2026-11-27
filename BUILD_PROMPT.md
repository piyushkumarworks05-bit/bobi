# Claude Code build prompt — BOBI landing page + app

How to use: put this file at the repo root as `BUILD_PROMPT.md`, put `bob-mock-api-responses.json`
in `frontend/src/mocks/api-responses.json`, put your reference image in `frontend/design-refs/`,
then tell Claude Code: **"Read BUILD_PROMPT.md and do Phase 1 only. Stop and show me."**
Do one phase per session. The product name is **BOBI** (set once in `APP_NAME`).

---

## 0. Context and hard rules

**Product:** BOBI, an AI data analyst that *checks your data and asks before it assumes*.
The user uploads CSV/Excel/JSON → the engine fixes only safe things and asks plain-language
questions about anything uncertain (units, duplicates, blanks, dates, what counts as revenue) →
after the user confirms, it analyses verified data and shows insights labelled **Fact**,
**Correlation** or **Hypothesis**, with every number traceable to its rows.

**Repo layout:** `backend/` = the existing Python engine (FastAPI). `frontend/` = what you build.

1. **Do not modify `backend/`** except in Phase 5, and only where that phase says.
2. **Never compute, round or reformat business numbers in the frontend.** Show the strings the API
   returns exactly (`"₹1.24 Cr"`, `"+3.4%"`). Only chart arrays (`series.values`, `trend`) are raw
   numbers, used only for plotting.
3. All API calls live in `frontend/src/lib/api.ts`. Config in `frontend/src/config.ts`:
   `APP_NAME`, `API_BASE_URL`, `USE_MOCK` (default `true`).
4. Mock mode returns the exact data in `src/mocks/api-responses.json` (real backend output). Do not
   rename fields. Mock answer/undo/confirm must update local state realistically.
5. Every POST sends `X-Review-Intent: local-review`. Errors are `{"error": "..."}`: show as-is.
6. Plain language in the UI. Never show internal ids (`q_…`, `r0000…`, `auto_…`, project ids).
7. Before writing UI code, load and follow the installed design skills: **impeccable**,
   **taste-skill**, **ui-ux-pro-max**, and Emil Kowalski's animation principles. Where they
   conflict with this file, this file wins.

## 1. Stack (use only what is listed, and only where listed)

- **Next.js (App Router) + TypeScript + Tailwind CSS v4**, deployed as a static-friendly app.
  Landing at `/` (server-rendered for SEO), auth at `/sign-in` `/sign-up`, app under `/app/*`.
- **Motion (framer-motion)** for UI transitions. **Lenis** smooth scroll on the landing page
  only (never inside `/app`). **GSAP + ScrollTrigger** only for the 2 scroll-driven landing
  sections named below.
- **React Three Fiber + @react-three/drei + shader gradient**: ONE hero 3D scene only (abstract
  chrome/frosted blob), lazy-loaded, client-only, paused when off-screen, static image fallback
  for mobile, low-power devices and `prefers-reduced-motion`.
- **Liquid glass** effect only on hero floating panels and the landing navbar. In the app, use
  plain CSS frosted glass (`backdrop-filter`), not the heavy effect.
- **Magic UI**: allowed for at most 3 components (number ticker, marquee for the logo/use-case
  strip, border beam on the primary CTA card). Restyle them to the monochrome tokens.
- **Recharts** for charts in the app. **lucide-react** icons (1.5px stroke).
- **Do NOT use Vanta** (overlaps with R3F, adds a second three.js). Do not stack multiple 3D
  scenes, multiple scroll libraries inside the app, or more than one animated background.
- Performance budget: landing LCP < 2.5s on 4G mobile, CLS < 0.05, 60fps scroll, JS for `/` under
  250 KB gzip excluding the lazy 3D chunk. Lighthouse ≥ 90 performance, ≥ 95 accessibility.

## 2. Design system: "monochrome glass, colour only for data"

The interface is monochrome. **Colour appears only where it carries analytical meaning:** charts,
trend chips, finding labels and data highlights. That contrast is the signature of the brand.

### 2.1 Interface tokens (CSS variables, light default + full dark theme)
| token | light | dark |
|---|---|---|
| `--canvas` | `#E8E9EB` (+ faint radial white highlight top-left) | `#0B0C0E` |
| `--glass` | `rgba(255,255,255,0.62)` + `blur(24px) saturate(140%)` + 1px `rgba(255,255,255,0.85)` inner border + soft shadow `0 20px 60px -20px rgba(0,0,0,0.18)` | `rgba(22,23,26,0.62)` + border `rgba(255,255,255,0.08)` |
| `--surface` (solid card) | `#FFFFFF` | `#151619` |
| `--ink` (hero cards, primary buttons, active pills) | `#0D0D0F` | `#F5F5F6` (inverted) |
| `--on-ink` | `#FFFFFF` | `#0D0D0F` |
| `--text` / `--text-2` / `--text-3` | `#0D0D0F` / `#55595F` / `#8A8E95` | `#F5F5F6` / `#A3A7AE` / `#6C7077` |
| `--line` | `#D8DADE` | `#26282C` |
| `--focus` | `#0D0D0F` 2px ring, 2px offset | `#F5F5F6` |

### 2.2 Analysis colours (charts and data only, never for buttons or chrome)
- **Categorical series** (in this order): `#4F6BED` indigo · `#14B8A6` teal · `#F59E0B` amber ·
  `#EC4899` pink · `#8B5CF6` violet · `#0EA5E9` sky · `#84CC16` lime · `#F97316` orange.
  Max 6 series per chart; group the rest as "Other" in `#A3A7AE`.
- **Primary single series** (e.g. revenue by month): indigo `#4F6BED` line 2px + area gradient
  `#4F6BED` 22% → 0%. On black hero cards use `#8EA2FF` with a faint glow.
- **Up / down**: `#16A34A` / `#DC2626` (dark: `#4ADE80` / `#F87171`), used for change chips,
  positive/negative bars and waterfall steps. Never red/green alone: add ▲/▼ and the sign.
- **Sequential** (heatmaps, intensity): `#EEF2FF → #C7D2FE → #818CF8 → #4F46E5 → #312E81`.
- **Diverging** (vs target, mix shift): `#DC2626 → #FCA5A5 → #F3F4F6 → #86EFAC → #16A34A`.
- **Finding labels**: Fact = indigo solid pill; Correlation = teal outline pill;
  Hypothesis = amber dashed-outline pill with tooltip "A possible explanation to confirm with
  your team, not a proven cause".
- **Question highlights** (cells the engine is unsure about): amber `#F59E0B` 18% fill +
  2px amber left border; selected answer tile border `--ink`.
- Charts: gridlines `--line` at 60% opacity, horizontal only; axis text `--text-3` 12px;
  tooltip = glass card with tabular numbers; bars 6px top radius; animate in once (600ms).
- Check every colour pair for ≥ 3:1 contrast against its background (≥ 4.5:1 for text) in both
  themes. Charts must also be readable in greyscale (vary lightness, not just hue).

### 2.3 Type, shape, motion
- Font: **Inter Display** for headings (or "Geist"), **Inter** for UI, **Geist Mono / JetBrains
  Mono** for the analyst log and data ids. `tabular-nums` on every number.
- Scale: 72/56/40/28/20/16/14/12 (landing hero 56–72px, tight -0.03em). Weights 400/500/600.
- 8px grid. Radii: app shell 32px, cards 24px, inputs 14px, pills full. Icon buttons 40px circles.
- Motion (Emil Kowalski principles): 160–220ms, `cubic-bezier(0.22, 1, 0.36, 1)`; enter = fade +
  6–8px rise, stagger 40ms; no bounce on data; numbers tick up once; respect reduced motion.

## 3. Landing page `/` (conversion-focused; every section earns its place)

Navbar: liquid-glass pill, logo + name left; links (How it works, Why it's different, Security,
Pricing, FAQ); right: "Sign in" (text) + "Start free" (black pill). Shrinks on scroll.

1. **Hero**: 3D frosted chrome shape behind, slowly morphing (shader gradient, monochrome).
   - Eyebrow pill: "The AI analyst that asks before it assumes"
   - H1 (pick the best, A/B later): **"Your data has mistakes. Most AI tools hide them."** /
     **"Answers you can trust, from data you've checked."**
   - Sub: "Upload a spreadsheet. BOBI finds what doesn't add up, asks you in plain
     language, then explains what's really happening in your business, with every number traced
     to its rows."
   - CTAs: "Start free, no card" (black pill) + "See a 60-second demo" (glass pill, scrolls to §4).
   - Floating glass panels around the shape, built from the mock data: a question card ("12
     revenue values look 100× too big. Paise instead of rupees?"), a KPI card ("₹1.24 Cr, ▲ 3.4%")
     and a Fact badge card. Panels drift subtly with the pointer (max 8px).
   - Under the fold line: trust row "CSV · Excel · JSON · Your original file is never changed".
2. **Problem** (hook): big statement "AI analysts guess. Guesses become decisions." Three short
   cards with real examples: "A blank discount treated as average, so margins are wrong",
   "Paise read as rupees, so revenue is 100× too high", "Returns counted as sales".
3. **How it works** (GSAP pinned scroll, 3 steps): Upload → Confirm → Understand. The pinned
   visual transforms from a messy table → a question card → an insights dashboard.
4. **Interactive demo** (signature section, no sign-up needed): the real Questions UI running on
   mock data. The visitor answers 3 questions and watches the KPIs update. End with "Do this with
   your own data →".
5. **Why it's different**: comparison table "BOBI" vs "Typical AI analysts" vs "Doing it
   in spreadsheets" on: asks before changing data, keeps the original, labels fact vs hypothesis,
   traces numbers to rows, time to first insight.
6. **What you get** (bento grid of glass + black cards): Question cards · Verified dataset with
   change history · Insights ranked by money at stake · "Why did it change?" breakdowns ·
   Dashboards · Ask your data (marked "coming soon") · Reports (marked "coming soon").
7. **Built for** (Magic UI marquee): D2C brands, Shopify/Amazon sellers, finance teams,
   operations, agencies; then one example story card for e-commerce.
8. **Trust and security**: your file is processed for analysis only; original never edited; every
   change logged and reversible; AI sees column names and summaries, not your full data.
   **Only claim what is true. No fake logos, testimonials, user counts or certifications.**
   Use "Early access" instead of social proof until real customers exist.
9. **Pricing**: "Free during early access" card + "Talk to us" for teams (no invented prices).
10. **FAQ** (accordion, 6–8 items): what files, how big, is my data safe, what if I don't know an
    answer (skip, and results are marked), does it change my file, which currencies.
11. **Final CTA**: black full-width card, "Stop guessing. Start confirming." + "Start free".
12. **Footer**: product, company, legal (Privacy, Terms placeholders), theme toggle.

UX principles to apply and check: one primary action per screen; Hick's law (≤ 2 CTAs per
section); F/Z scanning in hero; Fitts (CTAs ≥ 44px); progressive disclosure; real product UI
over illustrations; reading width ≤ 68ch; every section answers one objection.

## 4. Auth (sign-up → app)

- Pages `/sign-up`, `/sign-in`: split layout: left glass panel with a rotating real question card,
  right form (Google button + email). After sign-up go to `/app` (onboarding: "Upload your first
  file" empty state).
- Use **Clerk** (or Supabase Auth) behind an `AuthProvider` interface in `src/lib/auth.ts`, so it
  can be swapped. Protect `/app/*` with middleware. In mock mode, a "Continue with demo" button.
- The frontend sends the session token as `Authorization: Bearer <token>` on every API call once
  auth exists. **The backend does not check users yet: Phase 5 adds that.** Until then, never
  invite real customers.

## 5. The app `/app/*` (designed around the engine's API)

App shell: floating rounded glass panel on the canvas (24px margin). Left glass sidebar: logo;
Home; New analysis; and for an open project: Overview, Questions (black count pill), Insights,
Dashboard, Ask your data, Changes; bottom: theme toggle, account menu, "Backend connected" dot
(`GET /api/v1/health`) or grey "Demo data" in mock mode. Top bar: page title (28–40px), project
name + stage pill, search pill (UI only), circular icon buttons.

**Route by `stage` from `GET /api/v1/projects/{id}/status`:** `empty`→Upload ·
`checking`/`applying`/`analysing`→Progress · `needs_answers`→Questions · `ready`→Insights ·
`failed`→Failed. Stage pill text: Checking, Needs your input, Analysing, Ready, Failed.

| Screen | API | Must show |
|---|---|---|
| Home | `GET /api/v1/projects` | project cards: name, filename, rows, stage pill, "N questions open", updated time, action by stage; empty state with one CTA |
| New analysis | `POST /projects` `{name,business_type,goal}` → `POST /projects/{id}/files` (multipart `file`) | glass drop zone (.csv .tsv .xlsx .json .jsonl, 25 MB, check before upload), name, business type pills, goal; Progress while the upload request is pending (up to ~60s, poll status in parallel); upload can return 200 `{status:"failed", error}` |
| Progress | `GET /status` every 1.5s | black hero card with big %, bar, `message`; monospace "Analyst log" from `log`; steps Check → Confirm → Analyse |
| Questions (most important) | `GET /questions`, `POST /questions/{qid}/answer` `{option_id \| null, apply_to_similar}` | "Before I analyse, I need you to confirm {total} things"; segmented progress; left list (severity dot, check when answered); right card: `title`, `question`, "Why it matters: {why}", preview table (`preview` may be null; highlight cells by `row_id`+`column`; "+{more_rows} more rows"), option tiles (`label` + `effect`), "Recommended" pill on `recommended_option` (may be null), "Apply to {similar_count} similar" checkbox, Skip / Back / Save and next, keys 1–4 + Enter; final summary + "Confirm and analyse" (`POST /confirm`); note "Nothing changes until you confirm. Your original file is always kept." |
| Changes | `GET /changes`, `POST /changes/{id}/undo` | list; Undo only if `undoable`; after undo reload questions + changes, toast "Undone. I'll ask you about this instead." |
| Insights | `GET /insights` | `warnings` banner; black hero "Executive summary" (`summary`) + chips from `definitions`; KPI grid (value, change chip coloured by sign, `note`, sparkline from `trend`); findings with label pills, `impact`, "See the data →" |
| Evidence | finding `evidence_url` or `/evidence/{question id}` | right sheet: `note`, table of `columns`/`rows` (rows are string arrays) |
| Dashboard | `GET /dashboard` | chart grid from `charts` (`type` line/bar, `x`, `series[{name, values}]`) using the analysis palette; first chart as black hero card |
| Ask your data | `POST /chat` `{message}` | chat with text/table/chart/label/evidence; suggested prompts; backend currently replies "coming next": render normally |
| Failed | status `error` | message + "Try another file" + "Back to projects" |

Rules: questions only while `needs_answers`; insights/dashboard/evidence return 409 before `ready`
(show error + link to the right screen); `answer` is null or `{option_id, skipped, via_similar}`;
undo only before confirm; skeletons shaped like final cards for waits > 300ms; tables scroll
inside cards; sidebar → icons < 1100px, bottom tab bar < 768px; full keyboard support.

## 6. Phases (stop after each and show screenshots)

1. **Foundation**: Next.js app, tokens (both themes), typography, glass/ink primitives, buttons,
   pills, cards, chart theme with the analysis palette, `api.ts` + mock mode, a `/styleguide` page
   showing every component and a sample of every chart type.
2. **App screens on mock data**: Questions → Insights + Evidence → Progress → Home/New analysis →
   Dashboard → Changes → Ask your data. Run the complete flow end to end in mock mode.
3. **Landing page**: sections 1–12, then the hero 3D scene and scroll sections last, then
   performance pass to meet the budget.
4. **Auth**: sign-up/sign-in, protected `/app`, demo mode.
5. **Connect the real backend** (only now touch `backend/`): set `USE_MOCK=false`; run backend with
   `ANALYST_CORS_ORIGINS=http://localhost:3000`; run the full flow on
   `backend/tests/fixtures/ecommerce_orders_messy.csv`; fix any mismatch **in the frontend** unless
   the backend is wrong. Then add backend auth: verify the Bearer token and store an owner id on
   each project so users only see their own projects (with tests). Backend tests must stay green.
6. **Quality pass**: run the ux-audit / impeccable checks, Lighthouse, axe accessibility, both
   themes, 375px to 1440px, reduced motion. Fix everything found.

Deliver a README with run commands for both apps and the list of env variables.

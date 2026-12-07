# Product

<!-- impeccable:product-schema 1 -->

Source: written from BUILD_PROMPT.md and LANDING_COPY.md (the owner's own briefs). No separate
interview was run; every fact below comes from those two files.

## Platform

web

## Stack

Next.js (App Router) + TypeScript + Tailwind CSS v4 in `frontend/`; existing Python FastAPI
engine in `backend/`. Full library allow-list and where each may be used: BUILD_PROMPT.md §1.

## Users

Founders, D2C/e-commerce operators and finance/ops people who make decisions from exported
spreadsheets and cannot afford a full-time analyst. Also agencies and consultants who hand
numbers to clients.

## Product Purpose

BOBI is an AI data analyst. The user uploads CSV/TSV/Excel/JSON; the engine fixes only harmless
things, asks plain-language questions about anything that could change a number (units,
duplicates, blanks, dates, what counts as revenue), and only after the user confirms does it
analyse the verified data. Success: answers the user can defend, every figure traced to its rows.

## Positioning

The AI analyst that asks before it assumes. Others compete on speed and confidence; BOBI competes
on being right. The enemy is confident wrong answers.

## Operating Context

Upload → Confirm (question cards with highlighted rows, undoable safe fixes) → Understand
(insights labelled Fact / Correlation / Hypothesis, evidence tables, dashboards). The original
file is never edited; every change is versioned and logged.

## Capabilities and Constraints

- The frontend never computes, rounds or reformats business numbers; it shows API strings as-is.
  Only chart arrays are raw numbers, used for plotting.
- Plain language only; never show internal ids.
- Ask your data is live (needs an AI key on the server). Reports & slides, Forecasts: coming soon.
- The backend verifies Clerk session tokens and keeps each user's projects separate. Users can delete a project,
  which removes its file, versions, answers and insights from the server.

## Brand Commitments

- Name: BOBI. Voice: plain, confident, a little provocative, never hype (LANDING_COPY.md).
- Banned words: revolutionize, unlock, leverage, seamless, cutting-edge, game-changer,
  supercharge, AI-powered (as a headline), insights at your fingertips, magic.
- Visual system is pinned in BUILD_PROMPT.md §2: monochrome glass, colour only for data.

## Evidence on Hand

- Real engine output: `frontend/src/mocks/api-responses.json` (sample e-commerce file, 2,427 rows).
- No customers, logos, testimonials, user counts, certifications or prices exist. Use
  "Early access"; never fabricate social proof.

## Product Principles

1. Ask, never assume: any decision that could change a number belongs to the user.
2. The original is sacred: every fix is a new version, visible and undoable.
3. Label certainty: Fact, Correlation or Hypothesis, always.
4. Every number has a receipt: one click to the rows behind it.
5. No question overload: harmless fixes are automatic; similar questions are grouped.

## Accessibility & Inclusion

Lighthouse accessibility ≥ 95; text contrast ≥ 4.5:1, chart marks ≥ 3:1 in both themes; charts
readable in greyscale; up/down never by colour alone (▲/▼ and sign); full keyboard support;
respect reduced motion.

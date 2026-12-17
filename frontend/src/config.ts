/** App-wide settings. Change the product name here only. */
export const APP_NAME = "BOBI";

/** Where the engine lives. Used only when USE_MOCK is false. */
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

/** Demo mode: answer every call from src/mocks/api-responses.json. */
export const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
export const SUPABASE_KEY = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || "";
export const HOSTED = Boolean(SUPABASE_URL && SUPABASE_KEY && process.env.NEXT_PUBLIC_API_BASE_URL);
export const USE_MOCK = !HOSTED && process.env.NEXT_PUBLIC_USE_MOCK !== "false";

/**
 * "Talk to us", "Contact" and the Privacy and Terms pages link here. Set NEXT_PUBLIC_CONTACT_HREF to your real
 * address (mailto:you@yourdomain.com) or a booking link. The example.com default is a placeholder.
 */
export const CONTACT_HREF = process.env.NEXT_PUBLIC_CONTACT_HREF || "mailto:hello@example.com";

/**
 * Real sign-in turns on when a Clerk publishable key is set (NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY,
 * plus CLERK_SECRET_KEY on the server). Without it the app runs in demo mode behind a cookie.
 */
export const AUTH_CONFIGURED = Boolean(process.env.NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY);

/** "Continue with demo" is offered on mock data, or whenever real sign-in is not set up yet. */
export const DEMO_ALLOWED = USE_MOCK || !AUTH_CONFIGURED;

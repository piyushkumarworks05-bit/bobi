/** App-wide settings. Change the product name here only. */
export const APP_NAME = "BOBI";

/** Where the engine lives. Used only when USE_MOCK is false. */
export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

/** Demo mode: answer every call from src/mocks/api-responses.json. */
export const USE_MOCK = process.env.NEXT_PUBLIC_USE_MOCK !== "false";

/** "Talk to us" on the landing page. Placeholder: replace with your real contact address or booking link. */
export const CONTACT_HREF = "mailto:hello@example.com";

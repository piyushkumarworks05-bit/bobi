import type { Metadata } from "next";
import { APP_NAME, CONTACT_HREF } from "@/config";
import { LegalPage } from "@/components/legal/LegalPage";

export const metadata: Metadata = { title: "Privacy" };

/*
 * Written to match how the product actually works (see DEPLOY.md). It is not legal advice:
 * the operator should add their legal entity, have it reviewed for their business and the laws
 * where they sell, and update it if they change providers.
 */
export default function Privacy() {
  return (
    <LegalPage title="Privacy policy" updated="7 December 2026">
      <section>
        <p>
          {APP_NAME} turns the spreadsheets you upload into checked insights. This page explains what we keep, where it
          goes and how to delete it. We don&rsquo;t sell your data or share it with advertisers.
        </p>
      </section>

      <section>
        <h2>What we store</h2>
        <ul>
          <li>
            <strong className="text-fg">Your account.</strong> Sign-in is handled by Supabase, which stores your email
            address and sign-in details. If you choose Google, Google shares your email and basic profile with Supabase. We use your Supabase user ID to identify your projects.
          </li>
          <li>
            <strong className="text-fg">Your projects.</strong> Each project&rsquo;s name, business type and goal, the file
            you upload, every cleaned version of it, your answers to our questions, the changes we made, and the
            insights and dashboard built from it.
          </li>
          <li>
            <strong className="text-fg">Technical records.</strong> Our server sees your IP address, which we use to
            apply rate limits and keep the service running. Your browser keeps your sign-in session and your light or
            dark theme choice. We don&rsquo;t use advertising or analytics trackers.
          </li>
        </ul>
      </section>

      <section>
        <h2>Where it lives</h2>
        <p>
          Project data is processed on Render and stored encrypted in Supabase and is never shown to other users: each account can reach only its
          own projects. Traffic between your browser and the service is encrypted (HTTPS).
        </p>
      </section>

      <section>
        <h2>Ask your data and AI providers</h2>
        <p>
          When you ask a question in Ask, we send your question, your column names, a short profile of the data and a
          few sample rows to Google Gemini, Groq or NVIDIA. If a service is unavailable or rate limited, another listed provider may receive the same request. The AI reads the question and words the answer;
          every number is computed and checked on our server. When you request an AI briefing summary, the business name, goal and findings including figures are sent to the provider.
          SQL assistance sends your request, column names and any SQL you choose to include. AI-assisted investigation steps share analysis evidence.
          Review the material for sensitive details before using these features.
        </p>
      </section>

      <section>
        <h2>Sources, reviews and exports</h2>
        <p>When monitoring is enabled, the source reference is saved in your encrypted workspace.
          Optional scheduled checks can run while signed out. Brevo processes the verified email address for requested notifications. World Bank comparisons share country, sector and year only. New snapshots are separate projects. Stopping checks removes the saved monitoring reference.
          Successful SQL statements are retained in project history. Review files share a briefing snapshot with the chosen account.
          Deleting a project does not recall files that have already been downloaded or shared.</p>
      </section>
      <section>
        <h2>How long we keep it, and deleting it</h2>
        <p>
          We keep a project until you delete it. Open the project, choose the options button next to its name, then{" "}
          <em>Delete project</em>. That removes the file, every version, your answers and the insights from our server
          straight away. Copies in our server backups disappear as old backups are replaced. To close your account and
          remove everything, <a href={CONTACT_HREF}>contact us</a>.
        </p>
      </section>

      <section>
        <h2>Your rights</h2>
        <p>
          You can ask for a copy of your data, a correction or deletion at any time by{" "}
          <a href={CONTACT_HREF}>contacting us</a>. Depending on where you live, you may also be able to complain to
          your data protection authority.
        </p>
      </section>

      <section>
        <h2>Changes to this policy</h2>
        <p>If we change what we collect or who we share it with, we&rsquo;ll update this page and its date first.</p>
      </section>
    </LegalPage>
  );
}

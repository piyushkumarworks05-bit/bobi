import type { Metadata } from "next";
import Link from "next/link";
import { APP_NAME, CONTACT_HREF } from "@/config";
import { LegalPage } from "@/components/legal/LegalPage";

export const metadata: Metadata = { title: "Terms" };

/*
 * Plain-language terms that match how the product works. Not legal advice: the operator should
 * add their legal entity, governing law and pricing terms, and have it reviewed before launch.
 */
export default function Terms() {
  return (
    <LegalPage title="Terms of use" updated="7 December 2026">
      <section>
        <p>
          These terms cover your use of {APP_NAME}. By creating an account or uploading a file, you agree to them.
        </p>
      </section>

      <section>
        <h2>Your data stays yours</h2>
        <ul>
          <li>You keep all rights to the files you upload and to the results.</li>
          <li>
            You give us permission to store and process your files only to run the service for you, as described in our{" "}
            <Link href="/privacy">Privacy policy</Link>.
          </li>
          <li>
            Only upload data you&rsquo;re allowed to share with us. Don&rsquo;t upload passwords, card numbers, health
            records or other sensitive personal data. {APP_NAME} is built for business data such as orders and sales.
          </li>
        </ul>
      </section>

      <section>
        <h2>Using the service fairly</h2>
        <ul>
          <li>Keep your sign-in to yourself. You&rsquo;re responsible for what happens in your account.</li>
          <li>
            Don&rsquo;t try to reach other people&rsquo;s data, overload the service, get around its limits, or upload
            anything harmful or unlawful.
          </li>
          <li>Uploads are limited in size and the service may rate-limit heavy use so it stays fast for everyone.</li>
        </ul>
      </section>

      <section>
        <h2>About the results</h2>
        <p>
          {APP_NAME} checks its numbers against your data and shows the evidence behind each finding. Even so, results
          depend on the data you upload and the answers you give. They&rsquo;re there to support your decisions, not
          replace your judgement or professional advice. Check anything important before acting on it.
        </p>
      </section>

      <section>
        <h2>Availability and changes</h2>
        <p>
          We work to keep {APP_NAME} running and your data safe, but the service is provided as it is, without a
          guarantee that it will always be available or error-free. We may change or stop features. If we make a change
          that affects you materially, we&rsquo;ll tell you in advance where we reasonably can.
        </p>
      </section>

      <section>
        <h2>Ending your use</h2>
        <p>
          You can delete any project at any time, and stop using the service whenever you like. To close your account,{" "}
          <a href={CONTACT_HREF}>contact us</a>. We may suspend accounts that break these terms.
        </p>
      </section>

      <section>
        <h2>Liability</h2>
        <p>
          To the extent the law allows, we aren&rsquo;t liable for indirect or consequential losses, such as lost profit,
          arising from your use of the service. Nothing in these terms limits rights you have under consumer law that
          can&rsquo;t be limited.
        </p>
      </section>
    </LegalPage>
  );
}

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { ctaOnInk } from "./cta";

export function FinalCta() {
  return (
    <section aria-labelledby="cta-title" className="px-5 pb-24 sm:px-8 lg:pb-32">
      <div className="reveal ink relative mx-auto max-w-[1200px] overflow-hidden rounded-[36px] px-6 py-20 text-center sm:px-12 sm:py-28">
        <span aria-hidden className="border-beam" />
        <h2 id="cta-title" className="mx-auto max-w-[16ch] text-[40px] font-semibold leading-[1.04] tracking-[-0.035em] sm:text-[56px] lg:text-[72px]">
          Stop guessing. Start confirming.
        </h2>
        <p className="mx-auto mt-6 max-w-[48ch] text-[18px] leading-[1.55] text-on-ink-2">
          Upload a file, answer a few questions, and see what your numbers really say.
        </p>
        <div className="mt-10 flex justify-center">
          <Link href="/sign-up" className={ctaOnInk}>
            Start free <ArrowRight aria-hidden size={18} strokeWidth={1.75} />
          </Link>
        </div>
        <p className="mt-4 text-meta text-on-ink-2">Free during early access. No card.</p>
      </div>
    </section>
  );
}

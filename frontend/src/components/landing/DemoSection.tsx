import { demoSteps } from "./data";
import { Demo } from "./Demo";
import { Section, SectionHead } from "./Section";

export function DemoSection() {
  return (
    <Section id="demo" labelledBy="demo-title">
      <SectionHead
        id="demo-title"
        eyebrow="Try it"
        title="Answer three questions. Watch the numbers appear."
        lede="This is the real question screen, running on a sample store's orders. Nothing is calculated until you answer."
      />
      <div className="reveal mt-12">
        <Demo steps={demoSteps} />
      </div>
    </Section>
  );
}

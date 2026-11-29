"use client";

import { useRef } from "react";
import { site } from "@/lib/content";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/**
 * Section 4: the process as a horizontal journey. Again no pin: a tall parent with a 100vh
 * sticky child; vertical scroll through the parent slides the row of steps sideways.
 */
export default function HorizontalProcess() {
  const root = useRef<HTMLElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const steps = site.process;

  useGSAP(() => {
    const el = track.current;
    if (!el || reducedMotion()) return;
    const distance = () => Math.max(0, el.scrollWidth - window.innerWidth + 48);
    gsap.to(el, {
      x: () => -distance(),
      ease: "none",
      scrollTrigger: {
        trigger: root.current, start: "top top", end: "bottom bottom", scrub: 0.8,
        invalidateOnRefresh: true,
      },
    });
    gsap.to(".proc-bar", {
      scaleX: 1, ease: "none",
      scrollTrigger: { trigger: root.current, start: "top top", end: "bottom bottom", scrub: true },
    });
  }, { scope: root });

  return (
    <section ref={root} style={{ height: `${Math.max(steps.length, 3) * 70 + 100}vh` }}>
      <div className="sticky top-0 flex h-screen flex-col justify-center gap-12 overflow-hidden">
        <div className="mx-auto flex w-full max-w-7xl items-end justify-between gap-6 px-6">
          <div>
            <p className="text-xs uppercase tracking-[0.25em] text-muted">How we work</p>
            <h2 className="font-display mt-3 text-4xl font-semibold sm:text-6xl">From idea to impact</h2>
          </div>
          <div className="hidden h-px w-48 bg-white/10 sm:block">
            <div className="proc-bar bg-gradient h-px w-full origin-left scale-x-0" />
          </div>
        </div>
        <div ref={track} className="flex w-max gap-6 px-6 lg:pl-[max(1.5rem,calc((100vw-80rem)/2+1.5rem))]">
          {steps.map((s) => (
            <article key={s.step}
              className="group flex h-[22rem] w-[80vw] max-w-[26rem] flex-col justify-between rounded-3xl border border-white/10 bg-surface p-8 transition-colors hover:border-white/25">
              <span className="font-display text-7xl font-semibold text-gradient">{s.step}</span>
              <div className="space-y-3">
                <h3 className="font-display text-3xl font-semibold">{s.title}</h3>
                <p className="text-muted">{s.text}</p>
              </div>
            </article>
          ))}
        </div>
      </div>
    </section>
  );
}

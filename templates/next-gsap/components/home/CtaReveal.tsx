"use client";

import Link from "next/link";
import { useRef } from "react";
import Magnetic from "@/components/Magnetic";
import { site } from "@/lib/content";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** Section 6: a big closing line whose words light up one by one as you scroll. */
export default function CtaReveal() {
  const root = useRef<HTMLElement>(null);
  const words = site.cta.title.split(/\s+/);

  useGSAP(() => {
    if (reducedMotion()) return;
    gsap.fromTo(".cta-word", { opacity: 0.15 }, {
      opacity: 1, stagger: 0.1, ease: "none",
      scrollTrigger: { trigger: root.current, start: "top 75%", end: "center 45%", scrub: true },
    });
  }, { scope: root });

  return (
    <section ref={root} className="mx-auto max-w-7xl px-6 pb-32 pt-12">
      <div className="rounded-[2.5rem] border border-white/10 bg-surface px-8 py-20 text-center sm:px-16">
        <h2 className="font-display mx-auto max-w-4xl text-4xl font-semibold leading-tight sm:text-7xl">
          {words.map((w, i) => <span key={i} className="cta-word">{w} </span>)}
        </h2>
        <p className="mx-auto mt-6 max-w-xl text-lg text-muted">{site.cta.text}</p>
        <div className="mt-10">
          <Magnetic>
            <Link href={site.cta.button.href} data-cursor="hover"
              className="bg-gradient inline-flex items-center gap-2 rounded-full px-8 py-4 text-lg font-semibold text-bg">
              {site.cta.button.label} <span aria-hidden>→</span>
            </Link>
          </Magnetic>
        </div>
      </div>
    </section>
  );
}

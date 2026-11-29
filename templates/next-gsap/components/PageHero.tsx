"use client";

import { useRef } from "react";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** Title block for inner pages: label, big headline sliding up, intro text. */
export default function PageHero({ label, title, intro }: { label: string; title: string; intro?: string }) {
  const root = useRef<HTMLElement>(null);

  useGSAP(() => {
    if (reducedMotion()) return;
    gsap.from(".ph-line > span", { yPercent: 110, duration: 1, ease: "power4.out", stagger: 0.08 });
    gsap.from(".ph-fade", { y: 20, opacity: 0, duration: 0.8, delay: 0.3, stagger: 0.1, ease: "power3.out" });
  }, { scope: root });

  return (
    <section ref={root} className="mx-auto max-w-7xl px-6 pb-16 pt-20 sm:pt-28">
      <p className="ph-fade mb-6 text-xs uppercase tracking-[0.25em] text-muted">{label}</p>
      <h1 className="font-display max-w-5xl text-5xl font-semibold leading-[1.05] tracking-tight sm:text-7xl">
        {title.split(/\s+/).map((w, i) => (
          <span key={i} className="ph-line inline-block overflow-hidden pb-2 align-top">
            <span className="inline-block">{w}&nbsp;</span>
          </span>
        ))}
      </h1>
      {intro && <p className="ph-fade mt-8 max-w-2xl text-lg text-muted sm:text-xl">{intro}</p>}
    </section>
  );
}

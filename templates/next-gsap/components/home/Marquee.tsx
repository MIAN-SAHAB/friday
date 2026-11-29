"use client";

import { useRef } from "react";
import { site } from "@/lib/content";
import { gsap, reducedMotion, ScrollTrigger, useGSAP } from "@/lib/gsap";

/** Section 2: endless ribbon of keywords; it speeds up and flips direction with your scroll. */
export default function Marquee() {
  const root = useRef<HTMLElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const items = [...site.marquee, ...site.marquee];

  useGSAP(() => {
    if (!track.current || reducedMotion()) return;
    const loop = gsap.to(track.current, { xPercent: -50, duration: 30, ease: "none", repeat: -1 });
    ScrollTrigger.create({
      trigger: root.current,
      start: "top bottom",
      end: "bottom top",
      onUpdate: (self) => {
        const v = self.getVelocity() / 300;
        const dir = self.direction;
        gsap.to(loop, { timeScale: dir * Math.max(1, Math.min(Math.abs(v), 6)), duration: 0.3, overwrite: true });
        gsap.to(loop, { timeScale: dir, duration: 1.2, delay: 0.3, overwrite: false });
      },
    });
  }, { scope: root });

  return (
    <section ref={root} aria-label="What we do" className="overflow-hidden border-y border-white/10 py-8">
      <div ref={track} className="flex w-max gap-12 whitespace-nowrap">
        {items.map((m, i) => (
          <span key={i} className="font-display flex items-center gap-12 text-4xl font-semibold sm:text-6xl">
            <span className={i % 2 ? "text-muted/60" : ""}>{m}</span>
            <span aria-hidden className="text-gradient">✦</span>
          </span>
        ))}
      </div>
    </section>
  );
}

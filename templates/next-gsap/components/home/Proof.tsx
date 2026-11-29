"use client";

import { useEffect, useRef, useState } from "react";
import { site } from "@/lib/content";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** Section 5: numbers that count up on arrival, then client quotes you can flip through. */
export default function Proof() {
  const root = useRef<HTMLElement>(null);
  const [active, setActive] = useState(0);
  const quotes = site.testimonials;

  useGSAP(() => {
    gsap.utils.toArray<HTMLElement>(".stat-num").forEach((el) => {
      const end = Number(el.dataset.value ?? 0);
      if (reducedMotion()) {
        el.textContent = String(end);
        return;
      }
      const o = { v: 0 };
      gsap.to(o, {
        v: end, duration: 2, ease: "power2.out",
        scrollTrigger: { trigger: el, start: "top 85%" },
        onUpdate: () => { el.textContent = String(Math.round(o.v)); },
      });
    });
  }, { scope: root });

  // Quotes rotate by themselves until the visitor takes over.
  const [auto, setAuto] = useState(true);
  useEffect(() => {
    if (!auto || quotes.length < 2) return;
    const t = setInterval(() => setActive((a) => (a + 1) % quotes.length), 6000);
    return () => clearInterval(t);
  }, [auto, quotes.length]);

  useGSAP(() => {
    // Only movement here: visibility is the opacity class, so inactive quotes stay hidden.
    gsap.fromTo(`.quote-${active}`, { y: 24 }, { y: 0, duration: 0.7, ease: "power3.out" });
  }, { scope: root, dependencies: [active] });

  const go = (d: number) => {
    setAuto(false);
    setActive((a) => (a + d + quotes.length) % quotes.length);
  };

  return (
    <section ref={root} className="mx-auto max-w-7xl space-y-24 px-6 py-32">
      <div className="grid grid-cols-2 gap-6 lg:grid-cols-4">
        {site.stats.map((s) => (
          <div key={s.label} className="rounded-3xl border border-white/10 bg-surface p-8">
            <p className="font-display text-5xl font-semibold sm:text-6xl">
              <span className="stat-num" data-value={s.value}>0</span>
              <span className="text-gradient">{s.suffix}</span>
            </p>
            <p className="mt-3 text-muted">{s.label}</p>
          </div>
        ))}
      </div>

      {quotes.length > 0 && (
        <div className="grid gap-10 lg:grid-cols-[1fr_2fr]">
          <div className="space-y-6">
            <p className="text-xs uppercase tracking-[0.25em] text-muted">Kind words</p>
            <div className="flex gap-3">
              <button onClick={() => go(-1)} aria-label="Previous" data-cursor="hover"
                className="grid h-12 w-12 place-items-center rounded-full border border-white/15 transition-colors hover:bg-white/10">←</button>
              <button onClick={() => go(1)} aria-label="Next" data-cursor="hover"
                className="grid h-12 w-12 place-items-center rounded-full border border-white/15 transition-colors hover:bg-white/10">→</button>
            </div>
            <div className="flex gap-2">
              {quotes.map((_, i) => (
                <button key={i} onClick={() => { setAuto(false); setActive(i); }} aria-label={`Quote ${i + 1}`}
                  className={`h-1 rounded-full transition-all ${i === active ? "bg-gradient w-10" : "w-4 bg-white/20"}`} />
              ))}
            </div>
          </div>
          <div className="grid">
            {quotes.map((q, i) => (
              <figure key={q.name} style={{ gridArea: "1 / 1" }} aria-hidden={i !== active}
                className={`quote-${i} space-y-6 transition-opacity ${i === active ? "opacity-100" : "pointer-events-none opacity-0"}`}>
                <blockquote className="font-display text-3xl font-medium leading-snug sm:text-4xl">“{q.quote}”</blockquote>
                <figcaption className="text-muted"><span className="text-ink">{q.name}</span> · {q.role}</figcaption>
              </figure>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

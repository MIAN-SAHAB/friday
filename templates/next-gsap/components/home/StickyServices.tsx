"use client";

import Link from "next/link";
import { useRef } from "react";
import Icon from "@/components/Icon";
import { site } from "@/lib/content";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/**
 * Section 3: services as a stack of cards. No GSAP pin: a tall parent (one screen per card)
 * contains a 100vh `sticky` child; scroll progress through the parent drives the cards.
 * The cards share one grid cell, so they overlap without absolute positioning.
 */
export default function StickyServices() {
  const root = useRef<HTMLElement>(null);
  const services = site.services;

  useGSAP(() => {
    if (reducedMotion()) return;
    const cards = gsap.utils.toArray<HTMLElement>(".svc-card");
    gsap.set(cards.slice(1), { yPercent: 115, rotate: 4 });
    const tl = gsap.timeline({
      scrollTrigger: { trigger: root.current, start: "top top", end: "bottom bottom", scrub: 0.6 },
    });
    cards.forEach((card, i) => {
      if (i === 0) return;
      tl.to(card, { yPercent: 0, rotate: 0, ease: "power2.out" }, i - 1)
        .to(cards[i - 1], { scale: 0.92, opacity: 0.45, ease: "none" }, i - 1)
        .to(".svc-count", { innerText: i + 1, snap: { innerText: 1 }, ease: "none", duration: 0.2 }, i - 0.6);
    });
  }, { scope: root });

  return (
    <section ref={root} style={{ height: `${services.length * 100}vh` }}>
      <div className="sticky top-0 flex h-screen items-center overflow-hidden">
        <div className="mx-auto grid w-full max-w-7xl items-center gap-12 px-6 lg:grid-cols-[1fr_1.3fr]">
          <div className="space-y-6">
            <p className="text-xs uppercase tracking-[0.25em] text-muted">What we do</p>
            <h2 className="font-display text-4xl font-semibold leading-tight sm:text-6xl">
              Services built to <span className="text-gradient">grow</span> you
            </h2>
            <p className="font-display text-2xl text-muted">
              <span className="svc-count text-ink">1</span> / {services.length}
            </p>
            <Link href="/services" data-cursor="hover" className="inline-flex items-center gap-2 text-sm text-muted hover:text-ink">
              All services <Icon name="arrow" className="h-4 w-4" />
            </Link>
          </div>
          <div className="grid">
            {services.map((s, i) => (
              <article key={s.title} style={{ gridArea: "1 / 1", zIndex: i }}
                className="svc-card flex min-h-[26rem] flex-col justify-between rounded-3xl border border-white/10 bg-surface p-8 shadow-2xl shadow-black/40 sm:p-10">
                <div className="flex items-start justify-between">
                  <span className="bg-gradient grid h-14 w-14 place-items-center rounded-2xl text-bg">
                    <Icon name={s.icon} className="h-7 w-7" />
                  </span>
                  <span className="font-display text-6xl font-semibold text-white/10">0{i + 1}</span>
                </div>
                <div className="space-y-4">
                  <h3 className="font-display text-3xl font-semibold sm:text-4xl">{s.title}</h3>
                  <p className="text-lg text-muted">{s.details}</p>
                  <ul className="flex flex-wrap gap-2 pt-2">
                    {s.points.map((p) => (
                      <li key={p} className="rounded-full border border-white/10 px-3 py-1 text-sm text-muted">{p}</li>
                    ))}
                  </ul>
                </div>
              </article>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}

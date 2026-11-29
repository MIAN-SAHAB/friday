"use client";

import Link from "next/link";
import { useRef } from "react";
import Magnetic from "@/components/Magnetic";
import { site } from "@/lib/content";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** Section 1: headline revealed word by word, glows that follow the mouse, fades as you scroll. */
export default function Hero() {
  const root = useRef<HTMLElement>(null);
  const h = site.hero;
  const highlight = (h.highlight ?? "").toLowerCase().split(/\s+/).filter(Boolean);
  const words = h.title.split(/\s+/);

  useGSAP(() => {
    if (reducedMotion()) return;
    const tl = gsap.timeline({ defaults: { ease: "power4.out" } });
    tl.from(".hero-eyebrow", { y: 20, opacity: 0, duration: 0.6 })
      .from(".hero-word > span", { yPercent: 110, duration: 1, stagger: 0.06 }, "-=0.2")
      .from(".hero-sub, .hero-actions", { y: 24, opacity: 0, duration: 0.8, stagger: 0.12 }, "-=0.6");

    // Content drifts up and fades while the hero scrolls away.
    gsap.to(".hero-content", {
      yPercent: -25, opacity: 0, ease: "none",
      scrollTrigger: { trigger: root.current, start: "top top", end: "bottom top", scrub: true },
    });

    // Glows follow the pointer with a lazy ease (decorative layer).
    const move = (e: PointerEvent) => {
      const dx = e.clientX / window.innerWidth - 0.5;
      const dy = e.clientY / window.innerHeight - 0.5;
      gsap.to(".glow-a", { x: dx * 120, y: dy * 120, duration: 1.4, ease: "power3.out" });
      gsap.to(".glow-b", { x: dx * -160, y: dy * -100, duration: 1.8, ease: "power3.out" });
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, { scope: root });

  return (
    <section ref={root} className="relative flex min-h-[calc(100vh-72px)] items-center overflow-hidden">
      {/* Decorative glows: the only absolutely positioned elements here. */}
      <div aria-hidden className="glow-a bg-gradient pointer-events-none absolute -left-32 top-10 h-[28rem] w-[28rem] rounded-full opacity-30 blur-[120px]" />
      <div aria-hidden className="glow-b pointer-events-none absolute -right-24 bottom-0 h-[24rem] w-[24rem] rounded-full bg-accent2 opacity-20 blur-[120px]" />

      <div className="hero-content mx-auto w-full max-w-7xl px-6 py-20">
        <p className="hero-eyebrow mb-6 inline-flex items-center gap-2 rounded-full border border-white/10 px-4 py-1.5 text-xs uppercase tracking-[0.25em] text-muted">
          <span className="bg-gradient h-1.5 w-1.5 rounded-full" /> {h.eyebrow}
        </p>
        <h1 className="font-display max-w-5xl text-5xl font-semibold leading-[1.02] tracking-tight sm:text-7xl lg:text-8xl">
          {words.map((w, i) => (
            <span key={i} className="hero-word inline-block overflow-hidden pb-2 align-top">
              <span className={`inline-block ${highlight.includes(w.toLowerCase().replace(/[^\w']/g, "")) ? "text-gradient" : ""}`}>
                {w}&nbsp;
              </span>
            </span>
          ))}
        </h1>
        <p className="hero-sub mt-8 max-w-xl text-lg text-muted sm:text-xl">{h.subtitle}</p>
        <div className="hero-actions mt-10 flex flex-wrap items-center gap-4">
          <Magnetic>
            <Link href={h.cta.href} data-cursor="hover"
              className="bg-gradient inline-flex items-center gap-2 rounded-full px-7 py-4 font-semibold text-bg">
              {h.cta.label} <span aria-hidden>→</span>
            </Link>
          </Magnetic>
          {h.secondaryCta && (
            <Link href={h.secondaryCta.href} data-cursor="hover"
              className="rounded-full border border-white/15 px-7 py-4 font-semibold transition-colors hover:border-white/40">
              {h.secondaryCta.label}
            </Link>
          )}
        </div>
      </div>
    </section>
  );
}

"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import Magnetic from "@/components/Magnetic";
import { site } from "@/lib/content";
import { gsap } from "@/lib/gsap";

/** Sticky header: hides while scrolling down, comes back on scroll up; full-screen menu on mobile. */
export default function Header() {
  const ref = useRef<HTMLElement>(null);
  const path = usePathname();
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    let last = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      setScrolled(y > 20);
      if (ref.current && !open) {
        gsap.to(ref.current, { yPercent: y > last && y > 120 ? -110 : 0, duration: 0.35, ease: "power2.out" });
      }
      last = y;
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [open]);

  useEffect(() => setOpen(false), [path]);

  return (
    <header ref={ref} className="sticky top-0 z-50">
      <div className={`mx-auto flex max-w-7xl items-center justify-between px-6 py-4 transition-colors duration-300 ${
        scrolled ? "bg-bg/70 backdrop-blur-md" : ""}`}>
        <Link href="/" className="font-display text-xl font-semibold tracking-tight" data-cursor="hover">
          {site.brand.name}
          <span className="text-gradient">.</span>
        </Link>
        <nav className="hidden items-center gap-8 md:flex">
          {site.nav.map((n) => (
            <Link key={n.href} href={n.href} data-cursor="hover"
              className={`relative text-sm transition-colors hover:text-ink ${path === n.href ? "text-ink" : "text-muted"}`}>
              {n.label}
              {path === n.href && <span className="bg-gradient mt-1 block h-px w-full" />}
            </Link>
          ))}
          <Magnetic>
            <Link href={site.hero.cta.href} data-cursor="hover"
              className="bg-gradient inline-block rounded-full px-5 py-2.5 text-sm font-semibold text-bg">
              {site.hero.cta.label}
            </Link>
          </Magnetic>
        </nav>
        <button onClick={() => setOpen(!open)} aria-label="Menu" aria-expanded={open}
          className="flex h-10 w-10 flex-col items-center justify-center gap-1.5 md:hidden">
          <span className={`h-px w-6 bg-ink transition ${open ? "translate-y-[3.5px] rotate-45" : ""}`} />
          <span className={`h-px w-6 bg-ink transition ${open ? "-translate-y-[3.5px] -rotate-45" : ""}`} />
        </button>
      </div>
      {open && (
        <nav className="flex min-h-[calc(100vh-72px)] flex-col gap-6 bg-bg px-6 py-10 md:hidden">
          {site.nav.map((n) => (
            <Link key={n.href} href={n.href} className="font-display text-4xl font-semibold">{n.label}</Link>
          ))}
        </nav>
      )}
    </header>
  );
}

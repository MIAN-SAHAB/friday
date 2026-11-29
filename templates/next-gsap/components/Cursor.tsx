"use client";

import { useEffect, useRef } from "react";
import { gsap } from "@/lib/gsap";

/** A soft follower cursor that grows over links/buttons (mouse devices only). */
export default function Cursor() {
  const dot = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = dot.current;
    if (!el || !window.matchMedia("(pointer: fine)").matches) return;
    el.style.display = "block";
    const x = gsap.quickTo(el, "x", { duration: 0.35, ease: "power3.out" });
    const y = gsap.quickTo(el, "y", { duration: 0.35, ease: "power3.out" });
    const move = (e: PointerEvent) => {
      x(e.clientX);
      y(e.clientY);
      const hover = (e.target as HTMLElement).closest("a, button, [data-cursor='hover']");
      gsap.to(el, { scale: hover ? 2.6 : 1, duration: 0.3 });
    };
    window.addEventListener("pointermove", move);
    return () => window.removeEventListener("pointermove", move);
  }, []);

  // Fixed + pointer-events-none: it floats above the page without affecting layout.
  return (
    <div ref={dot} aria-hidden
      className="pointer-events-none fixed left-0 top-0 z-[70] -ml-2 -mt-2 hidden h-4 w-4 rounded-full bg-white mix-blend-difference" />
  );
}

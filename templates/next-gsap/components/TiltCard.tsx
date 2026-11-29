"use client";

import { useRef } from "react";
import { gsap } from "@/lib/gsap";

/** A card that tilts toward the pointer and lights up where you hover. */
export default function TiltCard({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  const move = (e: React.PointerEvent) => {
    const el = ref.current;
    if (!el || e.pointerType !== "mouse") return;
    const r = el.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width;
    const py = (e.clientY - r.top) / r.height;
    gsap.to(el, { rotateY: (px - 0.5) * 10, rotateX: (0.5 - py) * 10, duration: 0.4, ease: "power2.out" });
    el.style.setProperty("--mx", `${px * 100}%`);
    el.style.setProperty("--my", `${py * 100}%`);
  };
  const leave = () => ref.current && gsap.to(ref.current, { rotateX: 0, rotateY: 0, duration: 0.6, ease: "power3.out" });

  return (
    <div style={{ perspective: "900px" }}>
      <div ref={ref} onPointerMove={move} onPointerLeave={leave} data-cursor="hover"
        style={{ transformStyle: "preserve-3d", backgroundImage: "radial-gradient(400px circle at var(--mx, 50%) var(--my, 0%), rgba(255,255,255,0.07), transparent 60%)" }}
        className={`rounded-3xl border border-white/10 bg-surface transition-colors hover:border-white/25 ${className}`}>
        {children}
      </div>
    </div>
  );
}

"use client";

import { useRef } from "react";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** Children fade and rise into place when they scroll into view (staggered). */
export default function Reveal({ children, className = "", stagger = 0.08, y = 40 }: {
  children: React.ReactNode; className?: string; stagger?: number; y?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useGSAP(() => {
    if (!ref.current || reducedMotion()) return;
    gsap.from(ref.current.children, {
      y,
      opacity: 0,
      duration: 0.9,
      ease: "power3.out",
      stagger,
      scrollTrigger: { trigger: ref.current, start: "top 85%" },
    });
  }, { scope: ref });

  return <div ref={ref} className={className}>{children}</div>;
}

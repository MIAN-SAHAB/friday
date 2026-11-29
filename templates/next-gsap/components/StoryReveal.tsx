"use client";

import { useRef } from "react";
import { gsap, reducedMotion, useGSAP } from "@/lib/gsap";

/** About page: the story's words brighten as you scroll through a tall parent with a 100vh sticky child. */
export default function StoryReveal({ text }: { text: string }) {
  const root = useRef<HTMLElement>(null);
  const words = text.split(/\s+/);

  useGSAP(() => {
    if (reducedMotion()) return;
    gsap.fromTo(".story-word", { opacity: 0.12 }, {
      opacity: 1, stagger: 0.05, ease: "none",
      scrollTrigger: { trigger: root.current, start: "top top", end: "bottom bottom", scrub: true },
    });
  }, { scope: root });

  return (
    <section ref={root} className="h-[220vh]">
      <div className="sticky top-0 flex h-screen items-center">
        <p className="font-display mx-auto max-w-5xl px-6 text-3xl font-medium leading-snug sm:text-5xl">
          {words.map((w, i) => <span key={i} className="story-word">{w} </span>)}
        </p>
      </div>
    </section>
  );
}

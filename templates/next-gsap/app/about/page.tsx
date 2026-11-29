import type { Metadata } from "next";
import PageHero from "@/components/PageHero";
import Reveal from "@/components/Reveal";
import TiltCard from "@/components/TiltCard";
import StoryReveal from "@/components/StoryReveal";
import { site } from "@/lib/content";

export const metadata: Metadata = { title: "About", description: site.about.intro };

export default function AboutPage() {
  const a = site.about;
  return (
    <>
      <PageHero label="About us" title={a.title} intro={a.intro} />

      <StoryReveal text={a.story} />

      <section className="mx-auto max-w-7xl px-6 py-24">
        <p className="mb-10 text-xs uppercase tracking-[0.25em] text-muted">What we believe</p>
        <Reveal className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {a.values.map((v, i) => (
            <TiltCard key={v.title} className="h-full space-y-4 p-8">
              <span className="font-display text-4xl font-semibold text-gradient">0{i + 1}</span>
              <h3 className="font-display text-2xl font-semibold">{v.title}</h3>
              <p className="text-muted">{v.text}</p>
            </TiltCard>
          ))}
        </Reveal>
      </section>

      <section className="mx-auto max-w-7xl px-6 pb-32">
        <p className="mb-10 text-xs uppercase tracking-[0.25em] text-muted">The team</p>
        <Reveal className="grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          {a.team.map((m) => (
            <div key={m.name} className="group space-y-4">
              <div className="bg-gradient grid aspect-[4/5] place-items-center rounded-3xl opacity-80 transition-opacity group-hover:opacity-100">
                <span className="font-display text-6xl font-semibold text-bg">
                  {m.name.split(" ").map((p) => p[0]).join("").slice(0, 2)}
                </span>
              </div>
              <div>
                <p className="font-display text-xl font-semibold">{m.name}</p>
                <p className="text-muted">{m.role}</p>
              </div>
            </div>
          ))}
        </Reveal>
      </section>
    </>
  );
}

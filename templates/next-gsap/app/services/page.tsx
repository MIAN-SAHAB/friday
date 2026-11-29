import type { Metadata } from "next";
import Link from "next/link";
import Icon from "@/components/Icon";
import PageHero from "@/components/PageHero";
import Reveal from "@/components/Reveal";
import TiltCard from "@/components/TiltCard";
import { site } from "@/lib/content";

export const metadata: Metadata = { title: "Services", description: site.services.map((s) => s.title).join(", ") };

export default function ServicesPage() {
  return (
    <>
      <PageHero label="Services" title={`What ${site.brand.name} can do for you`} intro={site.brand.description} />

      <Reveal className="mx-auto grid max-w-7xl gap-6 px-6 md:grid-cols-2 lg:grid-cols-3">
        {site.services.map((s) => (
          <TiltCard key={s.title} className="flex h-full flex-col gap-6 p-8">
            <span className="bg-gradient grid h-14 w-14 place-items-center rounded-2xl text-bg">
              <Icon name={s.icon} className="h-7 w-7" />
            </span>
            <h2 className="font-display text-3xl font-semibold">{s.title}</h2>
            <p className="text-muted">{s.summary}</p>
          </TiltCard>
        ))}
      </Reveal>

      <section className="mx-auto max-w-7xl space-y-6 px-6 py-28">
        {site.services.map((s, i) => (
          <Reveal key={s.title} className="grid gap-8 border-t border-white/10 pt-10 md:grid-cols-[auto_1fr_1fr]">
            <span className="font-display text-5xl font-semibold text-white/15">0{i + 1}</span>
            <div className="space-y-3">
              <h3 className="font-display text-3xl font-semibold">{s.title}</h3>
              <p className="text-lg text-muted">{s.details}</p>
            </div>
            <ul className="space-y-3">
              {s.points.map((p) => (
                <li key={p} className="flex items-center gap-3 text-lg">
                  <span className="bg-gradient h-2 w-2 rounded-full" /> {p}
                </li>
              ))}
            </ul>
          </Reveal>
        ))}
      </section>

      <section className="mx-auto max-w-7xl px-6 pb-32">
        <div className="flex flex-col items-start justify-between gap-6 rounded-[2.5rem] border border-white/10 bg-surface p-10 sm:flex-row sm:items-center sm:p-14">
          <h2 className="font-display max-w-xl text-3xl font-semibold sm:text-5xl">{site.cta.title}</h2>
          <Link href={site.cta.button.href} className="bg-gradient shrink-0 rounded-full px-8 py-4 font-semibold text-bg">
            {site.cta.button.label} →
          </Link>
        </div>
      </section>
    </>
  );
}

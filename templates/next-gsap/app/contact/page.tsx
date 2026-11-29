import type { Metadata } from "next";
import ContactForm from "@/components/ContactForm";
import PageHero from "@/components/PageHero";
import Reveal from "@/components/Reveal";
import { site } from "@/lib/content";

export const metadata: Metadata = { title: "Contact", description: site.contact.intro };

export default function ContactPage() {
  const b = site.brand;
  const rows = [
    { label: "Email", value: b.email, href: `mailto:${b.email}` },
    { label: "Phone", value: b.phone, href: `tel:${b.phone.replace(/\s/g, "")}` },
    { label: "Studio", value: b.address },
  ];
  return (
    <>
      <PageHero label="Contact" title={site.contact.title} intro={site.contact.intro} />
      <section className="mx-auto grid max-w-7xl gap-10 px-6 pb-32 lg:grid-cols-[1fr_1.4fr]">
        <Reveal className="space-y-8">
          {rows.map((r) => (
            <div key={r.label} className="border-t border-white/10 pt-6">
              <p className="text-xs uppercase tracking-[0.25em] text-muted">{r.label}</p>
              {r.href ? (
                <a href={r.href} className="font-display mt-2 block text-2xl font-semibold hover:text-accent">{r.value}</a>
              ) : (
                <p className="font-display mt-2 text-2xl font-semibold">{r.value}</p>
              )}
            </div>
          ))}
          <div className="flex flex-wrap gap-3 border-t border-white/10 pt-6">
            {b.socials.map((s) => (
              <a key={s.label} href={s.url} target="_blank" rel="noreferrer"
                className="rounded-full border border-white/15 px-5 py-2 text-sm transition-colors hover:bg-white/10">{s.label}</a>
            ))}
          </div>
        </Reveal>
        <ContactForm />
      </section>
    </>
  );
}

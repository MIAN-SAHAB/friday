import Link from "next/link";
import { site } from "@/lib/content";

export default function Footer() {
  const b = site.brand;
  return (
    <footer className="border-t border-white/10">
      <div className="mx-auto grid max-w-7xl gap-10 px-6 py-16 md:grid-cols-[2fr_1fr_1fr]">
        <div className="space-y-3">
          <p className="font-display text-2xl font-semibold">{b.name}<span className="text-gradient">.</span></p>
          <p className="max-w-sm text-muted">{b.description}</p>
        </div>
        <div className="space-y-2 text-sm">
          <p className="mb-3 text-xs uppercase tracking-widest text-muted">Pages</p>
          {site.nav.map((n) => (
            <Link key={n.href} href={n.href} className="block text-muted transition-colors hover:text-ink">{n.label}</Link>
          ))}
        </div>
        <div className="space-y-2 text-sm">
          <p className="mb-3 text-xs uppercase tracking-widest text-muted">Contact</p>
          <a href={`mailto:${b.email}`} className="block text-muted hover:text-ink">{b.email}</a>
          <a href={`tel:${b.phone.replace(/\s/g, "")}`} className="block text-muted hover:text-ink">{b.phone}</a>
          <p className="text-muted">{b.address}</p>
          <div className="flex flex-wrap gap-4 pt-2">
            {b.socials.map((s) => (
              <a key={s.label} href={s.url} target="_blank" rel="noreferrer" className="text-muted hover:text-ink">{s.label}</a>
            ))}
          </div>
        </div>
      </div>
      <p className="border-t border-white/5 py-6 text-center text-xs text-muted">
        © {new Date().getFullYear()} {b.name}. All rights reserved.
      </p>
    </footer>
  );
}

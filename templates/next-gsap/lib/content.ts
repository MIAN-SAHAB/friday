// All text, services and colours come from content/site.json, so a new client only needs a
// new JSON file. The type below documents the expected shape. The loader is forgiving: content
// is often written by an assistant, so obvious slips are corrected instead of breaking the site.
import data from "@/content/site.json";

export type Link = { label: string; href: string };

export type Site = {
  brand: {
    name: string;
    tagline: string;
    description: string;
    email: string;
    phone: string;
    address: string;
    socials: { label: string; url: string }[];
  };
  colors: { background: string; surface: string; text: string; muted: string; accent: string; accent2: string };
  nav: Link[];
  hero: { eyebrow: string; title: string; highlight?: string; subtitle: string; cta: Link; secondaryCta?: Link };
  marquee: string[];
  services: { title: string; summary: string; details: string; points: string[]; icon?: string }[];
  process: { step: string; title: string; text: string }[];
  stats: { value: number; suffix?: string; label: string }[];
  testimonials: { quote: string; name: string; role: string }[];
  cta: { title: string; text: string; button: Link };
  about: {
    title: string;
    intro: string;
    story: string;
    values: { title: string; text: string }[];
    team: { name: string; role: string }[];
  };
  contact: { title: string; intro: string; formNote?: string };
};

const PAGES = ["/", "/services", "/about", "/contact"];

/** "/#services" or "#contact" -> the real page ("/services", "/contact"); external links untouched. */
export function fixHref(href: string): string {
  if (!href || /^(https?:|mailto:|tel:)/.test(href)) return href || "/";
  const anchor = href.replace(/^\/?#/, "").toLowerCase();
  if (href.includes("#") && PAGES.includes(`/${anchor}`)) return `/${anchor}`;
  if (href === "/#" || href === "#") return "/";
  return href;
}

function normalise(raw: Site): Site {
  const link = (l: Link): Link => ({ ...l, href: fixHref(l.href) });
  return {
    ...raw,
    nav: (raw.nav ?? []).map(link),
    hero: { ...raw.hero, cta: link(raw.hero.cta), secondaryCta: raw.hero.secondaryCta && link(raw.hero.secondaryCta) },
    cta: { ...raw.cta, button: link(raw.cta.button) },
    stats: (raw.stats ?? []).map((s) => ({ ...s, value: Number(s.value) || 0 })),
    marquee: raw.marquee ?? [],
    testimonials: raw.testimonials ?? [],
    process: raw.process ?? [],
  };
}

// `unknown` first: the JSON is checked and repaired at runtime by normalise(), so a slip in
// the content file (e.g. "120" instead of 120) never fails the TypeScript build.
export const site = normalise(data as unknown as Site);

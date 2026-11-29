// Small inline icon set; services pick one by name in content/site.json.
const PATHS: Record<string, string> = {
  compass: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm4 6-2.5 5.5L8 16l2.5-5.5z",
  code: "M8 6 2 12l6 6M16 6l6 6-6 6M14 4l-4 16",
  megaphone: "M3 11v2a2 2 0 0 0 2 2h1l4 4V5L6 9H5a2 2 0 0 0-2 2zm11-4 6-3v16l-6-3",
  chart: "M3 3v18h18M7 15l4-4 3 3 6-6",
  heart: "M12 21s-7-4.5-9.5-9A5.5 5.5 0 0 1 12 6a5.5 5.5 0 0 1 9.5 6c-2.5 4.5-9.5 9-9.5 9z",
  spark: "M12 2v6M12 16v6M2 12h6M16 12h6M5 5l4 4M15 15l4 4M19 5l-4 4M9 15l-4 4",
  phone: "M7 2h10a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM11 18h2",
  camera: "M4 7h3l2-3h6l2 3h3v13H4zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  pen: "M4 20l4-1L19 8l-3-3L5 16zM14 6l3 3",
  globe: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM2 12h20M12 2c3 3 3 17 0 20M12 2c-3 3-3 17 0 20",
  users: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5",
  arrow: "M5 12h14M13 5l7 7-7 7",
};

// Names people (and assistants) tend to use, mapped onto the set above.
const ALIASES: Record<string, string> = {
  marketing: "chart", "digital-marketing": "chart", growth: "chart", analytics: "chart", seo: "search",
  social: "users", "social-media": "users", community: "users", team: "users",
  web: "code", website: "code", websites: "code", development: "code", app: "code", interactive: "code",
  design: "pen", branding: "pen", brand: "pen", content: "pen", writing: "pen",
  ads: "megaphone", advertising: "megaphone", campaign: "megaphone", campaigns: "megaphone", pr: "megaphone",
  photo: "camera", video: "camera", strategy: "compass", consulting: "compass", global: "globe", mobile: "phone",
};

export function iconPath(name = "spark"): string {
  const key = name.toLowerCase().trim().replace(/\s+/g, "-");
  return PATHS[key] ?? PATHS[ALIASES[key] ?? ""] ?? PATHS.spark;
}

export default function Icon({ name = "spark", className = "h-6 w-6" }: { name?: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth="1.6"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={iconPath(name)} />
    </svg>
  );
}

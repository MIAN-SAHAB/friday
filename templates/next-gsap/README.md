# Website (Next.js + TypeScript + Tailwind + GSAP)

Built from Friday's `next-gsap` template.

```bash
npm install
npm run dev     # http://localhost:3000
npm run build   # production build
```

- **All text, services and colours:** `content/site.json` (shape documented in `lib/content.ts`).
- **Homepage (6 sections):** `components/home/` · Hero · Marquee · StickyServices · HorizontalProcess · Proof · CtaReveal.
- **Pages:** `app/about`, `app/services`, `app/contact`.
- **Scroll scenes never use GSAP `pin`:** a tall parent with a `100vh` sticky child, driven by
  ScrollTrigger `scrub` on the parent. `absolute` is used only for decorative glows.
- Animations respect `prefers-reduced-motion`.

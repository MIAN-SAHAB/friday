import type { Metadata } from "next";
import type { CSSProperties } from "react";
import Cursor from "@/components/Cursor";
import Footer from "@/components/Footer";
import Header from "@/components/Header";
import { site } from "@/lib/content";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: `${site.brand.name} | ${site.brand.tagline}`, template: `%s | ${site.brand.name}` },
  description: site.brand.description,
};

const c = site.colors;
const vars = {
  "--c-bg": c.background,
  "--c-surface": c.surface,
  "--c-text": c.text,
  "--c-muted": c.muted,
  "--c-accent": c.accent,
  "--c-accent2": c.accent2,
} as CSSProperties;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" style={vars}>
      <body className="grain min-h-screen bg-bg text-ink">
        <Cursor />
        <Header />
        <main>{children}</main>
        <Footer />
      </body>
    </html>
  );
}

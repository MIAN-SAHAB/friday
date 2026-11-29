import type { PublicConfig } from "../api";
import { Button, Link, Logo, navigate } from "../ui";

const STEPS: [string, string][] = [
  ["Download", "Get Friday-Setup.exe (about 130 MB) for Windows 10 or 11."],
  ["Install", "Run it. Windows may say “Windows protected your PC”: click More info → Run anyway."],
  ["First start", "Friday sets herself up: Python, Ollama and the AI and voice models (about 15 GB, once)."],
  ["Sign in", "Click Sign in, use this account in your browser, and Friday unlocks with your profile."],
];

export function DownloadButton({ config, className = "" }: { config: PublicConfig | null; className?: string }) {
  if (!config?.installer_url) {
    return <span className={`rounded-full border border-line px-6 py-3.5 text-sm text-dim ${className}`}>Installer coming soon</span>;
  }
  return (
    <a href={config.installer_url}
       className={`grad-bg inline-flex items-center gap-2 rounded-full px-8 py-4 font-semibold text-bg hover:brightness-110 ${className}`}>
      <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 3v12m0 0-5-5m5 5 5-5M4 19h16" />
      </svg>
      Download for Windows
    </a>
  );
}

export default function Download({ config, signedIn }: { config: PublicConfig | null; signedIn: boolean }) {
  return (
    <div className="mx-auto max-w-5xl px-6">
      <header className="flex items-center justify-between py-6">
        <Link to="/"><Logo /></Link>
        <nav className="flex items-center gap-3 text-sm">
          {signedIn ? (
            <Button onClick={() => navigate("/account")}>Your account</Button>
          ) : (
            <>
              <Link to="/login" className="px-4 py-2 text-dim hover:text-ink">Sign in</Link>
              <Button onClick={() => navigate("/signup")}>Create account</Button>
            </>
          )}
        </nav>
      </header>

      <section className="rise py-16 text-center">
        <h1 className="text-4xl font-semibold tracking-tight sm:text-6xl">
          Get <span className="grad-text">Friday</span> for your PC
        </h1>
        <p className="mx-auto mt-5 max-w-xl text-dim">
          The desktop app runs everything locally: voice, chat, files, coding and images.
          You'll need a free account to sign in.
        </p>
        <div className="mt-10 flex flex-col items-center gap-3">
          <DownloadButton config={config} />
          <p className="text-xs text-dim">Windows 10/11 (64-bit) · NVIDIA GPU with 6 GB+ recommended · ~15 GB free space</p>
          {!signedIn && (
            <p className="text-sm text-dim">
              No account yet? <Link to="/signup" className="text-ink underline underline-offset-4">Create one first</Link>
            </p>
          )}
        </div>
      </section>

      <section className="mb-24 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {STEPS.map(([t, d], i) => (
          <div key={t} className="rise rounded-3xl border border-line bg-surface/70 p-6" style={{ animationDelay: `${i * 60}ms` }}>
            <span className="grad-text text-2xl font-semibold">0{i + 1}</span>
            <p className="mt-2 font-semibold">{t}</p>
            <p className="mt-1 text-sm leading-relaxed text-dim">{d}</p>
          </div>
        ))}
      </section>

      <footer className="border-t border-line py-8 text-center text-xs text-dim">
        © {new Date().getFullYear()} Friday · Built on open-source models
      </footer>
    </div>
  );
}

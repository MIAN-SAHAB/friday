import { useEffect, useState, type ReactNode } from "react";

// ---------------------------------------------------------------- tiny router
export function useRoute(): { path: string; query: URLSearchParams } {
  const [, force] = useState(0);
  useEffect(() => {
    const on = () => force((n) => n + 1);
    window.addEventListener("popstate", on);
    return () => window.removeEventListener("popstate", on);
  }, []);
  return { path: location.pathname, query: new URLSearchParams(location.search) };
}

export function navigate(to: string, replace = false): void {
  // Server routes (/api/...) need a real page load (redirect flows, cookies).
  if (to.startsWith("/api/")) {
    location.href = to;
    return;
  }
  history[replace ? "replaceState" : "pushState"]({}, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
  window.scrollTo(0, 0);
}

export function Link({ to, children, className = "" }: { to: string; children: ReactNode; className?: string }) {
  return (
    <a href={to} className={className} onClick={(e) => {
      if (e.metaKey || e.ctrlKey) return;
      e.preventDefault();
      navigate(to);
    }}>{children}</a>
  );
}

// ---------------------------------------------------------------- building blocks
export function Logo({ size = "text-xl" }: { size?: string }) {
  return (
    <Link to="/" className={`flex items-center gap-2 font-semibold ${size}`}>
      <span className="grad-bg h-6 w-6 rounded-full shadow-[0_0_18px] shadow-accent/50" />
      Friday
    </Link>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rise rounded-3xl border border-line bg-surface/90 p-8 shadow-2xl shadow-black/40 backdrop-blur ${className}`}>{children}</div>;
}

export function AuthShell({ title, subtitle, children }: { title: string; subtitle?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-12">
      <div className="mb-8"><Logo size="text-2xl" /></div>
      <Card className="w-full max-w-md">
        <h1 className="text-2xl font-semibold">{title}</h1>
        {subtitle && <p className="mt-2 text-sm text-dim">{subtitle}</p>}
        <div className="mt-6">{children}</div>
      </Card>
    </div>
  );
}

export function Field({ label, ...props }: { label: string } & React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm text-dim">{label}</span>
      <input {...props}
        className="w-full rounded-xl border border-line bg-bg px-4 py-3 outline-none transition focus:border-accent placeholder:text-dim/60" />
    </label>
  );
}

export function Button({ children, busy, variant = "primary", ...props }: {
  children: ReactNode; busy?: boolean; variant?: "primary" | "ghost" | "danger";
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const styles = {
    primary: "grad-bg text-bg font-semibold hover:brightness-110",
    ghost: "border border-line text-ink hover:bg-surface2",
    danger: "bg-danger/15 text-danger hover:bg-danger/25",
  }[variant];
  return (
    <button {...props} disabled={busy || props.disabled}
      className={`inline-flex items-center justify-center gap-2 rounded-full px-6 py-3 text-sm transition disabled:opacity-50 ${styles} ${props.className ?? ""}`}>
      {busy && <span className="h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent" />}
      {children}
    </button>
  );
}

export function Alert({ kind = "error", children }: { kind?: "error" | "ok" | "info"; children: ReactNode }) {
  const styles = { error: "bg-danger/10 text-danger", ok: "bg-ok/10 text-ok", info: "bg-accent/10 text-accent" }[kind];
  return <p className={`rounded-xl px-4 py-3 text-sm ${styles}`}>{children}</p>;
}

export function GoogleButton({ next }: { next?: string }) {
  const href = `/api/auth/google/start${next ? `?next=${encodeURIComponent(next)}` : ""}`;
  return (
    <a href={href} className="flex w-full items-center justify-center gap-3 rounded-full border border-line bg-bg px-6 py-3 text-sm transition hover:bg-surface2">
      <svg viewBox="0 0 48 48" className="h-5 w-5" aria-hidden>
        <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
        <path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
        <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
        <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
      </svg>
      Continue with Google
    </a>
  );
}

export function Divider({ text = "or" }: { text?: string }) {
  return (
    <div className="my-5 flex items-center gap-3 text-xs text-dim">
      <span className="h-px flex-1 bg-line" />{text}<span className="h-px flex-1 bg-line" />
    </div>
  );
}

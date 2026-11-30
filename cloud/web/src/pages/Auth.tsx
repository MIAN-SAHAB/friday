import { useEffect, useState } from "react";
import { api, ApiError, type Me, type PublicConfig } from "../api";
import { Alert, AuthShell, Button, Divider, Field, GoogleButton, Link, navigate } from "../ui";

const ERRORS: Record<string, string> = {
  link: "That confirmation link is invalid or expired. Sign in to get a new one.",
  google: "Google sign-in didn't complete. Please try again.",
  google_email: "Your Google account's email isn't verified.",
};

function strength(pw: string): { label: string; pct: number; ok: boolean } {
  let s = 0;
  if (pw.length >= 8) s++;
  if (pw.length >= 12) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/\d/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw)) s++;
  return { label: ["Too short", "Weak", "Fair", "Good", "Strong", "Very strong"][s], pct: (s / 5) * 100, ok: pw.length >= 8 };
}

export function Signup({ config, me }: { config: PublicConfig | null; me?: Me | null }) {
  const guest = !!me?.user.guest;
  const [name, setName] = useState(me?.user.name ?? "");
  const [email, setEmail] = useState(guest ? me!.user.email : "");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const s = strength(pw);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!s.ok) return setError("Use at least 8 characters for your password.");
    setBusy(true);
    setError("");
    try {
      // A guest becomes a real account in place, keeping its chats and environments.
      await (guest ? api.upgrade(email, pw, name) : api.signup(email, pw, name));
      navigate(`/check-email?email=${encodeURIComponent(email)}`);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title={guest ? "Create your full account" : "Create your account"}
      subtitle={guest ? "Your guest chats and environments come with you."
        : <>Already have one? <Link to={`/login${location.search}`} className="text-accent hover:underline">Sign in</Link></>}>
      {config?.google && <><GoogleButton next={new URLSearchParams(location.search).get("next") ?? ""} /><Divider /></>}
      <form onSubmit={submit} className="space-y-4">
        <Field label="Name" value={name} onChange={(e) => setName(e.target.value)} autoComplete="given-name" placeholder="What should Friday call you?" />
        <Field label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@example.com" />
        <div className="space-y-2">
          <Field label="Password" type="password" required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" placeholder="At least 8 characters" />
          {pw && (
            <div className="flex items-center gap-3 text-xs text-dim">
              <div className="h-1 flex-1 overflow-hidden rounded bg-line">
                <div className={`h-full transition-all ${s.pct > 50 ? "grad-bg" : "bg-warn"}`} style={{ width: `${s.pct}%` }} />
              </div>
              {s.label}
            </div>
          )}
        </div>
        {error && <Alert>{error}</Alert>}
        <Button busy={busy} type="submit" className="w-full">Create account</Button>
        <p className="text-center text-xs text-dim">We'll email you a link to confirm your address.</p>
      </form>
    </AuthShell>
  );
}

export function CheckEmail() {
  const email = new URLSearchParams(location.search).get("email") ?? "";
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  return (
    <AuthShell title="Check your email" subtitle={<>We sent a confirmation link to <b className="text-ink">{email || "your inbox"}</b>.</>}>
      <div className="space-y-4 text-sm text-dim">
        <p>Open it to activate your account. The link works for 24 hours. Can't find it? Check your spam folder.</p>
        {sent && <Alert kind="ok">Sent again. Give it a minute.</Alert>}
        {error && <Alert>{error}</Alert>}
        {email && (
          <Button variant="ghost" className="w-full" onClick={async () => {
            setError("");
            try { await api.resend(email); setSent(true); } catch (e) { setError((e as Error).message); }
          }}>Resend the email</Button>
        )}
        <p className="text-center"><Link to="/login" className="text-accent hover:underline">Back to sign in</Link></p>
      </div>
    </AuthShell>
  );
}

export function Login({ config, onSignedIn }: { config: PublicConfig | null; onSignedIn: () => Promise<boolean> }) {
  const q = new URLSearchParams(location.search);
  const next = q.get("next") ?? "";
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(ERRORS[q.get("error") ?? ""] ?? "");
  const [unverified, setUnverified] = useState(false);
  const [resent, setResent] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    setUnverified(false);
    try {
      const me = await api.login(email, pw);
      await onSignedIn();
      navigate(next || (me.profile.completed ? "/account" : "/onboarding"), true);
    } catch (err) {
      setError((err as Error).message);
      setUnverified(err instanceof ApiError && err.status === 403);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell title={next.startsWith("/api/device") ? "Sign in to Friday on this PC" : "Welcome back"}
      subtitle={<>New here? <Link to={`/signup${location.search}`} className="text-accent hover:underline">Create an account</Link></>}>
      {config?.google && <><GoogleButton next={next} /><Divider /></>}
      <form onSubmit={submit} className="space-y-4">
        <Field label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        <Field label="Password" type="password" required value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" />
        {error && <Alert>{error}</Alert>}
        {unverified && !resent && (
          <Button type="button" variant="ghost" className="w-full" onClick={async () => { await api.resend(email); setResent(true); }}>
            Send the confirmation email again
          </Button>
        )}
        {resent && <Alert kind="ok">Confirmation email sent.</Alert>}
        <Button busy={busy} type="submit" className="w-full">Sign in</Button>
        <p className="text-center text-sm"><Link to="/forgot" className="text-dim hover:text-ink">Forgot your password?</Link></p>
      </form>
      <Divider text="no account?" />
      <Button variant="ghost" className="w-full" onClick={() => navigate(`/guest${location.search}`)}>
        Continue as guest (email only)
      </Button>
    </AuthShell>
  );
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <AuthShell title="Reset your password" subtitle="Enter your email and we'll send you a reset link.">
      {done ? (
        <Alert kind="ok">If an account exists for {email}, a reset link is on its way. It works for 1 hour.</Alert>
      ) : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try { await api.forgot(email); } finally { setBusy(false); setDone(true); }
        }}>
          <Field label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <Button busy={busy} type="submit" className="w-full">Send reset link</Button>
        </form>
      )}
      <p className="mt-4 text-center text-sm"><Link to="/login" className="text-accent hover:underline">Back to sign in</Link></p>
    </AuthShell>
  );
}

export function Reset() {
  const token = new URLSearchParams(location.search).get("token") ?? "";
  const [pw, setPw] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (!token) setError("This reset link is incomplete."); }, [token]);
  return (
    <AuthShell title="Choose a new password">
      {done ? (
        <div className="space-y-4">
          <Alert kind="ok">Password updated. You've been signed out everywhere.</Alert>
          <Button className="w-full" onClick={() => navigate("/login")}>Sign in</Button>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setError("");
          try { await api.reset(token, pw); setDone(true); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
        }}>
          <Field label="New password" type="password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" />
          {error && <Alert>{error}</Alert>}
          <Button busy={busy} type="submit" className="w-full" disabled={!token}>Save password</Button>
        </form>
      )}
    </AuthShell>
  );
}

export function Guest({ onSignedIn }: { onSignedIn: () => Promise<boolean> }) {
  const next = new URLSearchParams(location.search).get("next") ?? "";
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <AuthShell title="Continue as a guest"
      subtitle="Just your email, no password. Create a full account any time and keep everything.">
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError("");
        try {
          await api.guest(email, name);
          await onSignedIn();
          navigate(next || "/chat", true);
        } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
      }}>
        <Field label="Name (optional)" value={name} onChange={(e) => setName(e.target.value)} autoComplete="given-name" placeholder="What should Friday call you?" />
        <Field label="Email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" placeholder="you@example.com" />
        {error && <Alert>{error}</Alert>}
        <Button busy={busy} type="submit" className="w-full">Continue as guest</Button>
        <p className="text-xs leading-relaxed text-dim">
          Guest access lives in this browser (and the Friday app you sign in to). Your chats and
          environments move into a full account when you create one.
        </p>
      </form>
      <p className="mt-4 text-center text-sm"><Link to={`/login${location.search}`} className="text-accent hover:underline">I have an account</Link></p>
    </AuthShell>
  );
}

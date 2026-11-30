import { useState } from "react";
import { api, type Me, type PublicConfig } from "../api";
import { Alert, Button, Card, Link, Logo, navigate } from "../ui";
import { DownloadButton } from "./Download";

function Environments({ me, onChange }: { me: Me; onChange: () => void }) {
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<unknown>) => {
    setError("");
    try { await fn(); onChange(); return true; } catch (e) { setError((e as Error).message); return false; }
  };
  return (
    <Card>
      <h2 className="text-xl font-semibold">Environments</h2>
      <p className="mt-1 text-sm text-dim">Workspaces for different projects. They follow your account to every PC you sign in on (folder access stays per PC).</p>
      <ul className="mt-5 space-y-2">
        {me.environments.length === 0 && <li className="text-sm text-dim">No environments yet. Create one here or in the app.</li>}
        {me.environments.map((e) => (
          <li key={e.id} className="group flex items-center gap-3 rounded-xl bg-bg/60 px-4 py-3">
            {editing === e.id ? (
              <form className="flex flex-1 gap-2" onSubmit={async (ev) => {
                ev.preventDefault();
                if (await run(() => api.renameEnv(e.id, editName))) setEditing(null);
              }}>
                <input autoFocus value={editName} onChange={(ev) => setEditName(ev.target.value)}
                  className="flex-1 rounded-lg border border-accent bg-bg px-3 py-1.5 outline-none" />
                <Button type="submit" className="px-4 py-1.5">Save</Button>
              </form>
            ) : confirm === e.id ? (
              <span className="flex flex-1 items-center gap-2 text-sm">
                <span className="flex-1 text-danger">Delete “{e.name}”?</span>
                <Button variant="danger" className="px-4 py-1.5" onClick={() => { setConfirm(null); run(() => api.deleteEnv(e.id)); }}>Delete</Button>
                <Button variant="ghost" className="px-4 py-1.5" onClick={() => setConfirm(null)}>Cancel</Button>
              </span>
            ) : (
              <>
                <span className="grad-bg h-2 w-2 rounded-full" />
                <span className="flex-1">{e.name}</span>
                <button className="text-sm text-dim opacity-0 group-hover:opacity-100 hover:text-ink" onClick={() => { setEditing(e.id); setEditName(e.name); }}>Rename</button>
                <button className="text-sm text-dim opacity-0 group-hover:opacity-100 hover:text-danger" onClick={() => setConfirm(e.id)}>Delete</button>
              </>
            )}
          </li>
        ))}
      </ul>
      <form className="mt-4 flex gap-2" onSubmit={async (e) => {
        e.preventDefault();
        if (name.trim() && await run(() => api.createEnv(name.trim()))) setName("");
      }}>
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} placeholder="New environment, e.g. Thesis"
          className="flex-1 rounded-xl border border-line bg-bg px-4 py-2.5 outline-none focus:border-accent placeholder:text-dim/60" />
        <Button type="submit" disabled={!name.trim()}>Add</Button>
      </form>
      {error && <div className="mt-3"><Alert>{error}</Alert></div>}
    </Card>
  );
}

export default function Account({ me, config, onChange }: { me: Me; config: PublicConfig | null; onChange: () => void }) {
  const welcome = new URLSearchParams(location.search).has("welcome");
  const a = me.profile.answers;
  const [deleting, setDeleting] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState("");
  const [error, setError] = useState("");
  const show = (k: string) => (Array.isArray(a[k]) ? (a[k] as string[]).join(", ") : (a[k] as string)) || "—";

  return (
    <div className="mx-auto max-w-4xl px-4 py-8">
      <header className="mb-10 flex items-center justify-between">
        <Logo />
        <div className="flex items-center gap-2">
          <Button onClick={() => navigate("/chat")}>Chat with Friday</Button>
          <Button variant="ghost" onClick={async () => { await api.logout(); onChange(); navigate("/", true); }}>Sign out</Button>
        </div>
      </header>

      {me.user.guest && (
        <Card className="mb-8 flex flex-col items-start gap-4 border-accent/40 sm:flex-row sm:items-center">
          <div className="flex-1">
            <h2 className="text-lg font-semibold">You're using Friday as a guest</h2>
            <p className="mt-1 text-sm text-dim">Create a full account to sign in anywhere. Your chats and environments come with you.</p>
          </div>
          <Button onClick={() => navigate("/signup")}>Create account</Button>
        </Card>
      )}
      {!me.user.guest && !me.user.email_verified && (
        <div className="mb-8"><Alert kind="info">Confirm your email to finish creating your account: we sent a link to {me.user.email}.</Alert></div>
      )}

      <h1 className="text-3xl font-semibold">
        {welcome ? "You're all set" : "Hi"}, <span className="grad-text">{(a.name as string) || me.user.name || "there"}</span>
      </h1>
      <p className="mt-2 text-dim">{me.user.email}{me.user.guest ? " · guest" : me.user.google ? " · signed in with Google" : ""}</p>

      <div className="mt-8 grid gap-5">
        <Card className="flex flex-col items-start gap-5 sm:flex-row sm:items-center">
          <div className="flex-1">
            <h2 className="text-xl font-semibold">Get Friday for Windows</h2>
            <p className="mt-1 text-sm text-dim">Install, open Friday and sign in with this account. Setup downloads the AI models on first run (about 15 GB).</p>
          </div>
          <DownloadButton config={config} />
        </Card>

        <Card>
          <div className="flex items-center justify-between">
            <h2 className="text-xl font-semibold">About you</h2>
            <Link to="/onboarding" className="text-sm text-accent hover:underline">Edit answers</Link>
          </div>
          <dl className="mt-5 grid gap-4 text-sm sm:grid-cols-2">
            {[["You are", "role"], ["Field", "field"], ["Friday helps with", "goals"], ["Working toward", "focus"],
              ["Best time", "schedule"], ["Style", "style"]].map(([label, k]) => (
              <div key={k}><dt className="text-dim">{label}</dt><dd className="mt-0.5">{show(k)}</dd></div>
            ))}
          </dl>
          {!me.profile.completed && (
            <div className="mt-5"><Alert kind="info">Finish the questions so Friday can personalize her help.</Alert></div>
          )}
        </Card>

        <Environments me={me} onChange={onChange} />

        <Card>
          <h2 className="text-xl font-semibold text-danger">Delete account</h2>
          <p className="mt-1 text-sm text-dim">Removes your account, answers and environments from our server. Everything Friday stored on your PCs stays there.</p>
          {deleting ? (
            <form className="mt-4 flex flex-wrap gap-2" onSubmit={async (e) => {
              e.preventDefault();
              setError("");
              try { await api.deleteAccount(confirmEmail); onChange(); navigate("/", true); } catch (err) { setError((err as Error).message); }
            }}>
              <input value={confirmEmail} onChange={(e) => setConfirmEmail(e.target.value)} placeholder={`Type ${me.user.email} to confirm`}
                className="min-w-0 flex-1 rounded-xl border border-danger/50 bg-bg px-4 py-2.5 outline-none" />
              <Button variant="danger" type="submit">Delete forever</Button>
              <Button variant="ghost" type="button" onClick={() => setDeleting(false)}>Cancel</Button>
            </form>
          ) : (
            <Button variant="danger" className="mt-4" onClick={() => setDeleting(true)}>Delete my account…</Button>
          )}
          {error && <div className="mt-3"><Alert>{error}</Alert></div>}
        </Card>
      </div>
    </div>
  );
}

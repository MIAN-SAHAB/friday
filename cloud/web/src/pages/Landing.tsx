import { Button, Link, Logo, navigate } from "../ui";

const FEATURES = [
  { t: "Talk naturally", d: "Say “Friday, …” and she answers out loud. Wake word, speech recognition and voice all run on your PC." },
  { t: "Your day, organized", d: "Reminders, to-dos, notes and Google Calendar with honest advice about your schedule." },
  { t: "Works on your files", d: "Trust a folder and she reads, writes and builds projects in it. Nothing outside it, ever." },
  { t: "Builds with you", d: "Websites, code and documents: she sets up projects, writes them and checks they build." },
  { t: "Makes pictures", d: "Describe an image and she paints it locally with FLUX, no cloud credits needed." },
  { t: "Thinks ahead", d: "She learns what you do and suggests what's useful next, on her own." },
];

export default function Landing({ signedIn }: { signedIn: boolean }) {
  return (
    <div className="mx-auto max-w-6xl px-6">
      <header className="flex items-center justify-between py-6">
        <Logo />
        <nav className="flex items-center gap-3 text-sm">
          <Link to="/download" className="hidden px-4 py-2 text-dim hover:text-ink sm:inline">Download</Link>
          {signedIn ? (
            <>
              <Link to="/account" className="px-4 py-2 text-dim hover:text-ink">Account</Link>
              <Button onClick={() => navigate("/chat")}>Open chat</Button>
            </>
          ) : (
            <>
              <Link to="/login" className="px-4 py-2 text-dim hover:text-ink">Sign in</Link>
              <Button onClick={() => navigate("/signup")}>Get Friday</Button>
            </>
          )}
        </nav>
      </header>

      <section className="rise py-20 text-center sm:py-28">
        <p className="mx-auto mb-6 w-fit rounded-full border border-line px-4 py-1.5 text-xs uppercase tracking-[0.2em] text-dim">
          Private · runs on your own PC
        </p>
        <h1 className="mx-auto max-w-4xl text-5xl font-semibold leading-tight tracking-tight sm:text-7xl">
          Meet <span className="grad-text">Friday</span>, the assistant that lives on your computer
        </h1>
        <p className="mx-auto mt-6 max-w-2xl text-lg text-dim">
          Voice, calendar, files, coding and images, powered by open-source AI running on your own hardware.
          Your conversations never leave your PC, and you can chat with her right here in the browser too.
        </p>
        <div className="mt-10 flex flex-wrap justify-center gap-3">
          {signedIn ? (
            <Button onClick={() => navigate("/chat")} className="px-8 py-4 text-base">Chat with Friday</Button>
          ) : (
            <>
              <Button onClick={() => navigate("/signup")} className="px-8 py-4 text-base">Create your free account</Button>
              <Button variant="ghost" onClick={() => navigate("/guest")} className="px-8 py-4 text-base">Try it as a guest</Button>
            </>
          )}
          <Button variant="ghost" onClick={() => navigate("/download")} className="px-8 py-4 text-base">
            Download the desktop app
          </Button>
        </div>
      </section>

      <section className="grid gap-4 pb-24 sm:grid-cols-2 lg:grid-cols-3">
        {FEATURES.map((f, i) => (
          <div key={f.t} className="rise rounded-3xl border border-line bg-surface/70 p-7" style={{ animationDelay: `${i * 60}ms` }}>
            <span className="grad-bg mb-5 block h-1.5 w-10 rounded-full" />
            <h3 className="text-lg font-semibold">{f.t}</h3>
            <p className="mt-2 text-sm leading-relaxed text-dim">{f.d}</p>
          </div>
        ))}
      </section>

      <section className="mb-24 rounded-[2rem] border border-line bg-surface/70 p-10 text-center">
        <h2 className="text-3xl font-semibold">How it works</h2>
        <ol className="mx-auto mt-8 grid max-w-4xl gap-6 text-left sm:grid-cols-3">
          {[["Create an account", "Sign up with email or Google and tell Friday a little about you."],
            ["Install the app", "Download Friday for Windows. Setup installs everything she needs."],
            ["Start talking", "Open Friday, sign in, and say hello. She gets better the more you use her."]].map(([t, d], i) => (
            <li key={t} className="rounded-2xl bg-bg/60 p-6">
              <span className="grad-text text-3xl font-semibold">0{i + 1}</span>
              <p className="mt-3 font-semibold">{t}</p>
              <p className="mt-1 text-sm text-dim">{d}</p>
            </li>
          ))}
        </ol>
        <p className="mt-8 text-xs text-dim">Windows 10/11 · a recent NVIDIA GPU (6 GB+) recommended · ~15 GB free space</p>
      </section>

      <footer className="border-t border-line py-8 text-center text-xs text-dim">
        © {new Date().getFullYear()} Friday · Built on open-source models
      </footer>
    </div>
  );
}

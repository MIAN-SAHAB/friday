import { useCallback, useEffect, useState } from "react";
import { api, type Me, type PublicConfig } from "./api";
import Account from "./pages/Account";
import { CheckEmail, Forgot, Guest, Login, Reset, Signup } from "./pages/Auth";
import Chat from "./pages/Chat";
import Download from "./pages/Download";
import Landing from "./pages/Landing";
import Onboarding from "./pages/Onboarding";
import { navigate, useRoute } from "./ui";

const NEEDS_LOGIN = ["/account", "/onboarding", "/chat"];

export default function App() {
  const { path } = useRoute();
  const [me, setMe] = useState<Me | null | undefined>(undefined); // undefined = loading
  const [config, setConfig] = useState<PublicConfig | null>(null);

  const refresh = useCallback(async () => {
    try { setMe(await api.me()); return true; } catch { setMe(null); return false; }
  }, []);
  useEffect(() => { void refresh(); api.config().then(setConfig).catch(() => {}); }, [refresh]);

  // Route guards: signed-out users go to login (and come back afterwards). Guests may still
  // open sign-in / sign-up: that's how they turn into a full account and keep their data.
  useEffect(() => {
    if (me === undefined) return;
    const guest = !!me?.user.guest;
    if (me === null && NEEDS_LOGIN.includes(path)) {
      navigate(`/login?next=${encodeURIComponent(path + location.search)}`, true);
    } else if (me && !guest && path === "/account" && !me.profile.completed) {
      navigate("/onboarding", true);
    } else if (me && !guest && (path === "/login" || path === "/signup" || path === "/guest")) {
      const next = new URLSearchParams(location.search).get("next");
      navigate(next || (me.profile.completed ? "/chat" : "/onboarding"), true);
    }
  }, [me, path]);

  if (me === undefined) return <div className="grid min-h-screen place-items-center text-dim">Loading…</div>;

  switch (path) {
    case "/signup": return <Signup config={config} me={me} />;
    case "/check-email": return <CheckEmail />;
    case "/login": return <Login config={config} onSignedIn={refresh} />;
    case "/guest": return <Guest onSignedIn={refresh} />;
    case "/forgot": return <Forgot />;
    case "/reset": return <Reset />;
    case "/onboarding": return me ? <Onboarding me={me} onSaved={setMe} /> : null;
    case "/account": return me ? <Account me={me} config={config} onChange={refresh} /> : null;
    case "/chat": return me ? <Chat me={me} config={config} /> : null;
    case "/download": return <Download config={config} signedIn={!!me} />;
    default: return <Landing signedIn={!!me} />;
  }
}

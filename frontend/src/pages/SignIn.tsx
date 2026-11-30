import { useState } from "react";
import { api } from "../api";
import { FridayOrb } from "../components/orb/FridayOrb";
import { UpdateBanner } from "../components/Updates";
import { WindowControls } from "../components/WindowControls";
import { useFriday } from "../store/useFriday";

/** Shown while Friday has no verified account: sign-in happens in the browser on the Friday
 *  website; when it completes, the backend restarts signed in and this screen goes away. */
export function SignIn() {
  const account = useFriday((s) => s.account);
  const connected = useFriday((s) => s.connection === "open");
  const [waiting, setWaiting] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const offline = account?.status === "offline" || account?.status === "error";

  const signIn = async () => {
    setError("");
    setBusy(true);
    try {
      const { url } = await api.accountLogin();
      window.open(url, "_blank", "noopener"); // desktop app: opens in your default browser
      setWaiting(true);
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  const retry = async () => {
    setBusy(true);
    setError("");
    try {
      const st = await api.accountRetry();
      if (st.status !== "signed_in") setError(st.message || "Still can't reach the account server.");
    } catch (e) {
      setError(String((e as Error).message));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="flex h-full flex-col">
      <header className="drag flex h-10 shrink-0 items-center justify-end"><WindowControls /></header>
      <UpdateBanner />
      <div className="flex flex-1 flex-col items-center justify-center gap-6 px-6 pb-16 text-center">
        <div className="h-48 w-48"><FridayOrb state={waiting ? "listening" : "idle"} /></div>
        <div>
          <h1 className="text-3xl font-semibold">Sign in to <span className="grad-text">Friday</span></h1>
          <p className="mx-auto mt-3 max-w-md text-dim">
            {waiting
              ? "Finish signing in in your browser. Friday opens by herself once you're done."
              : offline
                ? account?.message || "Friday can't reach her account server right now."
                : account?.message || "Use your Friday account (email or Google). New here? You can create one on the next page."}
          </p>
        </div>
        {error && <p className="rounded-xl bg-danger/10 px-4 py-2 text-sm text-danger">{error}</p>}
        <div className="flex flex-wrap justify-center gap-3">
          {offline && !waiting && (
            <button onClick={retry} disabled={busy || !connected}
              className="rounded-full border border-line px-6 py-3 text-sm transition hover:bg-surface2 disabled:opacity-40">
              Try again
            </button>
          )}
          <button onClick={signIn} disabled={busy || !connected}
            className="grad-bg rounded-full px-8 py-3 font-semibold text-bg transition hover:brightness-110 disabled:opacity-40">
            {waiting ? "Open the sign-in page again" : "Sign in"}
          </button>
        </div>
        {!connected && <p className="text-xs text-dim">Starting Friday…</p>}
        <p className="max-w-sm text-xs text-dim">
          Your account keeps your profile and environments. Chats, files and voice stay on this PC.
        </p>
      </div>
    </div>
  );
}

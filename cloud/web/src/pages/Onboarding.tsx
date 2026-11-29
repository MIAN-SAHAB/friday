import { useEffect, useMemo, useState } from "react";
import { api, type Me, type Question } from "../api";
import { Alert, Button, Card, Logo, navigate } from "../ui";

type Answer = string | string[];

function Chip({ on, children, onClick }: { on: boolean; children: React.ReactNode; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={on}
      className={`rounded-full border px-4 py-2 text-sm transition ${on
        ? "border-accent bg-accent/15 text-ink shadow-[0_0_20px] shadow-accent/20"
        : "border-line text-dim hover:border-accent/50 hover:text-ink"}`}>
      {on && <span className="mr-1 text-accent">✓</span>}{children}
    </button>
  );
}

/** One question per screen: suggestion chips + an "Other" box for anything not listed. */
function QuestionStep({ q, value, onChange }: { q: Question; value: Answer | undefined; onChange: (v: Answer) => void }) {
  const list = Array.isArray(value) ? value : value ? [value] : [];
  const suggestions = q.suggestions ?? [];
  const custom = list.filter((x) => !suggestions.includes(x));
  const [other, setOther] = useState(custom.join(", "));

  const toggle = (s: string) => {
    if (q.type === "single") onChange(list[0] === s ? "" : s);
    else onChange(list.includes(s) ? list.filter((x) => x !== s) : [...list, s]);
  };
  const applyOther = (text: string) => {
    setOther(text);
    const picked = list.filter((x) => suggestions.includes(x));
    const extra = text.split(",").map((x) => x.trim()).filter(Boolean);
    if (q.type === "single") onChange(extra[0] ?? picked[0] ?? "");
    else onChange([...picked, ...extra]);
  };

  if (q.type === "text") {
    return (
      <textarea autoFocus rows={q.id === "notes" ? 4 : 1} value={(value as string) ?? ""}
        onChange={(e) => onChange(e.target.value)} placeholder={q.placeholder}
        className="w-full resize-none rounded-2xl border border-line bg-bg px-5 py-4 text-lg outline-none focus:border-accent placeholder:text-dim/60" />
    );
  }
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">
        {suggestions.map((s) => <Chip key={s} on={list.includes(s)} onClick={() => toggle(s)}>{s}</Chip>)}
      </div>
      {q.other && (
        <label className="block space-y-1.5">
          <span className="text-sm text-dim">{q.type === "multi" ? "Other (separate with commas)" : "Other"}</span>
          <input value={other} onChange={(e) => applyOther(e.target.value)} placeholder="Type your own…"
            className="w-full rounded-xl border border-line bg-bg px-4 py-3 outline-none focus:border-accent placeholder:text-dim/60" />
        </label>
      )}
    </div>
  );
}

export default function Onboarding({ me, onSaved }: { me: Me; onSaved: (m: Me) => void }) {
  const next = new URLSearchParams(location.search).get("next") ?? "";
  const [qs, setQs] = useState<Question[]>([]);
  const [answers, setAnswers] = useState<Record<string, Answer>>(me.profile.answers ?? {});
  const [step, setStep] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => { api.questions().then(setQs).catch((e) => setError(String(e.message))); }, []);
  useEffect(() => {
    if (!answers.name && me.user.name) setAnswers((a) => ({ ...a, name: me.user.name }));
  }, [me.user.name, answers.name]);

  const q = qs[step];
  const v = q ? answers[q.id] : undefined;
  const filled = Array.isArray(v) ? v.length > 0 : !!(v && String(v).trim());
  const last = step === qs.length - 1;
  const pct = useMemo(() => (qs.length ? ((step + (filled ? 1 : 0)) / qs.length) * 100 : 0), [step, filled, qs.length]);

  const save = async (finish: boolean) => {
    setBusy(true);
    setError("");
    try {
      const m = await api.saveAnswers(answers);
      onSaved(m);
      if (finish) navigate(next || "/account?welcome=1", true);
      else setStep((s) => s + 1);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!q) return <div className="grid min-h-screen place-items-center text-dim">{error || "Loading…"}</div>;

  return (
    <div className="mx-auto flex min-h-screen max-w-2xl flex-col px-4 py-8">
      <div className="mb-10 flex items-center justify-between">
        <Logo />
        <span className="text-sm text-dim">{step + 1} of {qs.length}</span>
      </div>
      <div className="mb-8 h-1 overflow-hidden rounded bg-line">
        <div className="grad-bg h-full transition-all duration-500" style={{ width: `${pct}%` }} />
      </div>
      {step === 0 && (
        <p className="mb-4 text-dim">A few quick questions so Friday knows who you are and how to help. You can change them any time.</p>
      )}
      <Card key={q.id} className="flex-none">
        <h1 className="mb-6 text-2xl font-semibold sm:text-3xl">{q.title}</h1>
        <QuestionStep q={q} value={v} onChange={(val) => setAnswers((a) => ({ ...a, [q.id]: val }))} />
        {error && <div className="mt-5"><Alert>{error}</Alert></div>}
        <div className="mt-8 flex items-center gap-3">
          {step > 0 && <Button variant="ghost" onClick={() => setStep(step - 1)}>Back</Button>}
          <span className="flex-1" />
          {!q.required && !filled && !last && (
            <button className="text-sm text-dim hover:text-ink" onClick={() => setStep(step + 1)}>Skip</button>
          )}
          <Button busy={busy} disabled={q.required && !filled} onClick={() => save(last)}>
            {last ? "Finish" : "Continue"}
          </Button>
        </div>
      </Card>
    </div>
  );
}

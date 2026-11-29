"use client";

import { useState } from "react";
import { site } from "@/lib/content";

type Field = "name" | "email" | "service" | "message";

/** Contact form with validation. Without a backend it opens the visitor's email app with the
 * message filled in (swap `submit` for an API call when the site gets a server). */
export default function ContactForm() {
  const [values, setValues] = useState<Record<Field, string>>({ name: "", email: "", service: "", message: "" });
  const [errors, setErrors] = useState<Partial<Record<Field, string>>>({});
  const [sent, setSent] = useState(false);

  const set = (k: Field) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) =>
    setValues((v) => ({ ...v, [k]: e.target.value }));

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const err: Partial<Record<Field, string>> = {};
    if (!values.name.trim()) err.name = "Please tell us your name.";
    if (!/^\S+@\S+\.\S+$/.test(values.email)) err.email = "Please enter a valid email.";
    if (values.message.trim().length < 10) err.message = "A few more words, please.";
    setErrors(err);
    if (Object.keys(err).length) return;
    const body = `${values.message}\n\n${values.name} (${values.email})${values.service ? `\nService: ${values.service}` : ""}`;
    window.location.href = `mailto:${site.brand.email}?subject=${encodeURIComponent(`New project: ${values.name}`)}&body=${encodeURIComponent(body)}`;
    setSent(true);
  };

  const input = "w-full rounded-2xl border border-white/10 bg-bg px-5 py-4 outline-none transition-colors placeholder:text-muted/60 focus:border-accent";

  if (sent) {
    return (
      <div className="rounded-3xl border border-white/10 bg-surface p-10 text-center">
        <p className="font-display text-3xl font-semibold">Thank you, {values.name.split(" ")[0]}!</p>
        <p className="mt-3 text-muted">Your email app should have opened with your message. We&apos;ll reply soon.</p>
        <button onClick={() => setSent(false)} className="mt-6 text-sm text-muted underline hover:text-ink">Send another</button>
      </div>
    );
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-5 rounded-3xl border border-white/10 bg-surface p-6 sm:p-10">
      <div className="grid gap-5 sm:grid-cols-2">
        <label className="space-y-2">
          <span className="text-sm text-muted">Name</span>
          <input value={values.name} onChange={set("name")} className={input} placeholder="Your name" autoComplete="name" />
          {errors.name && <span className="text-sm text-red-400">{errors.name}</span>}
        </label>
        <label className="space-y-2">
          <span className="text-sm text-muted">Email</span>
          <input type="email" value={values.email} onChange={set("email")} className={input} placeholder="you@company.com" autoComplete="email" />
          {errors.email && <span className="text-sm text-red-400">{errors.email}</span>}
        </label>
      </div>
      <label className="block space-y-2">
        <span className="text-sm text-muted">What do you need?</span>
        <select value={values.service} onChange={set("service")} className={input}>
          <option value="">Choose a service</option>
          {site.services.map((s) => <option key={s.title}>{s.title}</option>)}
          <option>Something else</option>
        </select>
      </label>
      <label className="block space-y-2">
        <span className="text-sm text-muted">Message</span>
        <textarea value={values.message} onChange={set("message")} rows={5} className={input} placeholder="Tell us about your project…" />
        {errors.message && <span className="text-sm text-red-400">{errors.message}</span>}
      </label>
      <button type="submit" data-cursor="hover" className="bg-gradient w-full rounded-full px-8 py-4 text-lg font-semibold text-bg transition hover:brightness-110">
        Send message
      </button>
      {site.contact.formNote && <p className="text-center text-xs text-muted">{site.contact.formNote}</p>}
    </form>
  );
}

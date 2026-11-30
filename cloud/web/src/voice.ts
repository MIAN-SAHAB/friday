// Voice in the browser (cloud mode): the browser's own speech recognition and speech synthesis,
// plus the mic's loudness for Friday's orb. Chrome and Edge support recognition; other browsers
// fall back to typing. (Chrome sends the audio to Google's speech service to transcribe it.)

type Recognition = {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  start: () => void; stop: () => void; abort: () => void;
  onresult: ((e: { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
};

const w = (typeof window === "undefined" ? {} : window) as unknown as {
  SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
const RecognitionImpl = w.SpeechRecognition ?? w.webkitSpeechRecognition;

export const canListen = !!RecognitionImpl;
export const canSpeak = typeof window !== "undefined" && "speechSynthesis" in window;

/** Live mic loudness 0..1, read every animation frame by the orb. */
export const micLevel = { value: 0 };

let micStream: MediaStream | null = null;
let micTimer = 0;

export async function startMicMeter(): Promise<void> {
  if (micStream) return;
  micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  const ctx = new AudioContext();
  const an = ctx.createAnalyser();
  an.fftSize = 512;
  ctx.createMediaStreamSource(micStream).connect(an);
  const buf = new Float32Array(an.fftSize);
  const tick = () => {
    an.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += v * v;
    micLevel.value = Math.min(1, Math.sqrt(sum / buf.length) * 6);
    micTimer = requestAnimationFrame(tick);
  };
  tick();
  (micStream as MediaStream & { _ctx?: AudioContext })._ctx = ctx;
}

export function stopMicMeter(): void {
  cancelAnimationFrame(micTimer);
  micStream?.getTracks().forEach((t) => t.stop());
  void (micStream as (MediaStream & { _ctx?: AudioContext }) | null)?._ctx?.close();
  micStream = null;
  micLevel.value = 0;
}

/** Listen for one request. onPartial gets the live caption; resolves with the final text
 *  ("" when nothing was said). */
export function listenOnce(onPartial: (t: string) => void): { done: Promise<string>; cancel: () => void } {
  if (!RecognitionImpl) return { done: Promise.resolve(""), cancel: () => {} };
  const r = new RecognitionImpl();
  r.lang = navigator.language?.startsWith("en") ? navigator.language : "en-US";
  r.interimResults = true;
  r.continuous = false;
  r.maxAlternatives = 1;
  let final = "";
  let cancelled = false;
  const done = new Promise<string>((resolve, reject) => {
    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        if (res.isFinal) final += res[0].transcript;
        else interim += res[0].transcript;
      }
      onPartial((final + interim).trim());
    };
    r.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed") {
        reject(new Error("Microphone access was blocked. Allow it in the address bar and try again."));
      }
    };
    r.onend = () => resolve(cancelled ? "" : final.trim());
  });
  r.start();
  return { done, cancel: () => { cancelled = true; r.abort(); } };
}

// ---------------------------------------------------------------- speaking
let chosen: SpeechSynthesisVoice | null = null;

function voice(): SpeechSynthesisVoice | null {
  if (chosen) return chosen;
  const all = speechSynthesis.getVoices().filter((v) => v.lang.startsWith("en"));
  // Natural-sounding voices first (Edge "Online (Natural)", Chrome "Google"), female like Friday.
  const rank = (v: SpeechSynthesisVoice) =>
    (/natural|online/i.test(v.name) ? 4 : 0) + (/google/i.test(v.name) ? 2 : 0) +
    (/aria|jenny|sonia|libby|female|zira|samantha|emma|ava/i.test(v.name) ? 2 : 0) +
    (v.lang === "en-US" || v.lang === "en-GB" ? 1 : 0);
  chosen = all.sort((a, b) => rank(b) - rank(a))[0] ?? null;
  return chosen;
}
if (canSpeak) speechSynthesis.onvoiceschanged = () => { chosen = null; };

/** Text fit for speaking: no markdown, links or emoji. */
export function speakable(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, " (code shown on screen) ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/[*_#>`~|]/g, "")
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, "")
    .replace(/\s+/g, " ")
    .trim();
}

/** Splits streamed text into finished sentences, keeping the unfinished tail. */
export class SentenceSplitter {
  private buf = "";
  feed(piece: string): string[] {
    this.buf += piece;
    // Everything up to the last sentence end that is followed by a space/newline is complete.
    const ends = [...this.buf.matchAll(/[.!?]["')\]]*\s+|\n+/g)];
    if (!ends.length) return [];
    const last = ends[ends.length - 1];
    const cut = (last.index ?? 0) + last[0].length;
    const done = this.buf.slice(0, cut);
    this.buf = this.buf.slice(cut);
    return done.split(/(?<=[.!?]["')\]]*)\s+|\n+/).map((s) => s.trim()).filter(Boolean);
  }
  flush(): string[] {
    const rest = this.buf.trim();
    this.buf = "";
    return rest ? [rest] : [];
  }
}

/** Speaks sentences in order; `speaking` is true while anything is queued or playing. */
export class Speaker {
  speaking = false;
  level = 0;            // fake "voice loudness" for the orb while speaking
  private pending = 0;
  private timer = 0;
  onIdle: (() => void) | null = null;

  say(text: string): void {
    const t = speakable(text);
    if (!t || !canSpeak) return;
    const u = new SpeechSynthesisUtterance(t);
    const v = voice();
    if (v) { u.voice = v; u.lang = v.lang; }
    u.rate = 1.03;
    this.pending++;
    this.speaking = true;
    this.pulse();
    u.onboundary = () => { this.level = 0.6 + Math.random() * 0.4; };
    u.onend = u.onerror = () => {
      this.pending = Math.max(0, this.pending - 1);
      if (!this.pending) this.finish();
    };
    speechSynthesis.speak(u);
  }

  private pulse(): void {
    cancelAnimationFrame(this.timer);
    const tick = () => {
      this.level *= 0.92;  // decays between word boundaries: looks like speech
      if (this.speaking) this.timer = requestAnimationFrame(tick);
    };
    tick();
  }

  private finish(): void {
    this.speaking = false;
    this.level = 0;
    this.onIdle?.();
  }

  stop(): void {
    if (canSpeak) speechSynthesis.cancel();
    this.pending = 0;
    if (this.speaking) this.finish();
  }
}

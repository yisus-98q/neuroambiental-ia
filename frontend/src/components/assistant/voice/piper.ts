/* Voz femenina local con Piper (es_MX «claude», Apache 2.0) sintetizada por el BACKEND en este equipo.
   Si el servidor no tiene Piper o falla, se habla con la voz del navegador (fallback) y la conversación no se corta. */
import { session } from "../../../services/api";
import type { TtsEvents, TtsHandle, TtsOptions, TtsProvider, VoiceInfo } from "./types";
import { browserTts } from "./webSpeech";

let ready: boolean | null = null;   // null = aún no se sabe
let voiceName = "es_MX-claude-high";

/** Pregunta al backend si Piper está instalado (una vez; se puede repetir tras iniciar sesión). */
export function probePiper(): Promise<boolean> {
  const token = session.token();
  if (!token) return Promise.resolve(false);
  return fetch("/api/neurovoice/tts/estado", { headers: { Authorization: `Bearer ${token}` } })
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => { ready = !!d?.disponible; if (d?.voz) voiceName = d.voz; return ready; })
    .catch(() => (ready = false));
}
if (typeof window !== "undefined") void probePiper();

export const piperTts: TtsProvider = {
  id: "piper", label: "Voz femenina local (Piper · es_MX)", kind: "local",
  privacy: "Local: el backend de este equipo sintetiza la voz; el texto no sale a internet.",
  available: () => ready === true,
  voices: (): VoiceInfo[] => [{ id: voiceName, name: "Claude (es_MX, femenina)", lang: "es-MX", local: true }],
  speak(text: string, opts: TtsOptions, ev: TtsEvents): TtsHandle {
    let ended = false, fallback: TtsHandle | null = null;
    const finish = () => { if (!ended) { ended = true; ev.onEnd(); } };
    const ctrl = new AbortController();
    const audio = new Audio();
    audio.volume = Math.min(Math.max(opts.volume, 0), 1);
    let url: string | null = null;
    const cleanup = () => { if (url) URL.revokeObjectURL(url); url = null; };
    audio.onplaying = () => ev.onStart?.();
    audio.onended = () => { cleanup(); finish(); };
    audio.onerror = () => { cleanup(); ev.onError?.("audio"); finish(); };
    const token = session.token();
    fetch("/api/neurovoice/tts", {
      method: "POST", signal: ctrl.signal,
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      // velocidad del asistente (1 = normal) → ritmo moderado por defecto (0,9)
      body: JSON.stringify({ texto: text, velocidad: Math.min(Math.max((opts.rate ?? 1) * 0.9, 0.5), 1.5) }),
    }).then(async (r) => {
      if (!r.ok) throw new Error(String(r.status));
      url = URL.createObjectURL(await r.blob());
      if (ended) return cleanup();
      audio.src = url;
      await audio.play();
    }).catch((e: Error) => {
      if (ended || e.name === "AbortError") return;
      ready = false;                       // Piper falló: el resto de la sesión usa la voz del navegador
      if (browserTts.available()) fallback = browserTts.speak(text, opts, { ...ev, onEnd: finish });
      else { ev.onError?.("piper"); finish(); }
    });
    return { cancel: () => { ctrl.abort(); audio.pause(); cleanup(); fallback?.cancel(); finish(); } };
  },
};

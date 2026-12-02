/* Proveedores del NAVEGADOR: reconocimiento con Web Speech API (en Chrome/Edge el audio se procesa en servidores de Google)
   y síntesis con speechSynthesis (voces instaladas en el sistema, locales). Las dependencias globales se leen en cada llamada
   (no al importar) para poder probarlas con sustitutos en Node. */
import type { SttEvents, SttOptions, SttProvider, SttSession, TtsEvents, TtsHandle, TtsOptions, TtsProvider, VoiceInfo } from "./types";

interface RecEvent { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }
interface Rec {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: RecEvent) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type RecCtor = new () => Rec;
const g = () => globalThis as unknown as {
  SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor;
  speechSynthesis?: SpeechSynthesis; SpeechSynthesisUtterance?: typeof SpeechSynthesisUtterance;
};
const recCtor = (): RecCtor | null => g().SpeechRecognition ?? g().webkitSpeechRecognition ?? null;

export const webSpeechStt: SttProvider = {
  id: "web-speech", label: "Reconocimiento del navegador (Web Speech)", kind: "navegador",
  privacy: "En Chrome y Edge el audio se envía a los servidores de Google para transcribirlo. Requiere consentimiento de la persona.",
  available: () => recCtor() !== null,
  start(opts: SttOptions, ev: SttEvents): SttSession {
    const Ctor = recCtor();
    if (!Ctor) throw new Error("Este navegador no tiene reconocimiento de voz.");
    const rec = new Ctor();
    rec.lang = opts.lang; rec.continuous = opts.continuous; rec.interimResults = false;
    rec.onresult = (e) => {
      if (opts.continuous) {   // cada frase final por separado
        for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) ev.onFinal(e.results[i][0].transcript);
      } else {                 // una sola cadena con todo lo dicho
        ev.onFinal(Array.from(e.results).map((r) => r[0].transcript).join(" "));
      }
    };
    rec.onerror = (e) => ev.onError(e.error);
    rec.onend = () => ev.onEnd();
    rec.start();
    return { stop: () => rec.stop(), abort: () => rec.abort() };
  },
};

export const browserTts: TtsProvider = {
  id: "browser-tts", label: "Voces del sistema (speechSynthesis)", kind: "navegador",
  privacy: "Local: el texto se sintetiza en este equipo con las voces instaladas; no sale del navegador.",
  available: () => !!g().speechSynthesis && !!g().SpeechSynthesisUtterance,
  voices(lang?: string): VoiceInfo[] {
    const all = g().speechSynthesis?.getVoices() ?? [];
    const base = lang ? lang.slice(0, 2).toLowerCase() : null;
    return all.filter((v) => !base || v.lang.toLowerCase().startsWith(base))
      .map((v) => ({ id: v.voiceURI, name: v.name, lang: v.lang, local: v.localService }));
  },
  speak(text: string, opts: TtsOptions, ev: TtsEvents): TtsHandle {
    const synth = g().speechSynthesis, Utt = g().SpeechSynthesisUtterance;
    if (!synth || !Utt) throw new Error("Este navegador no tiene síntesis de voz.");
    synth.cancel();                                   // una sola voz a la vez
    const u = new Utt(text);
    u.lang = opts.lang; u.volume = opts.volume; if (opts.rate) u.rate = opts.rate;
    if (opts.voiceId) { const v = synth.getVoices().find((x) => x.voiceURI === opts.voiceId); if (v) u.voice = v; }
    u.onstart = () => ev.onStart?.();
    u.onboundary = () => ev.onBoundary?.();
    u.onend = () => ev.onEnd();
    u.onerror = (e) => { ev.onError?.((e as SpeechSynthesisErrorEvent).error ?? "error"); ev.onEnd(); };
    synth.speak(u);
    return { cancel: () => synth.cancel() };
  },
};

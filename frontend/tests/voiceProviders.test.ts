// Proveedores de voz (node --test) con un reconocedor y un sintetizador SIMULADOS: se prueba el contrato, no el micrófono real.
import assert from "node:assert/strict";
import test from "node:test";
import { browserTts, webSpeechStt } from "../src/components/assistant/voice/webSpeech.ts";
import { createVoiceRegistry } from "../src/components/assistant/voice/registry.ts";

const G = globalThis as Record<string, unknown>;

class FakeRec {
  static last: FakeRec;
  lang = ""; continuous = false; interimResults = true; started = false; stopped = false; aborted = false;
  onresult: ((e: unknown) => void) | null = null; onerror: ((e: { error: string }) => void) | null = null; onend: (() => void) | null = null;
  constructor() { FakeRec.last = this; }
  start() { this.started = true; } stop() { this.stopped = true; } abort() { this.aborted = true; }
}
const res = (text: string, isFinal = true) => Object.assign([{ transcript: text }], { isFinal });

test("sin Web Speech el proveedor se declara no disponible y no arranca", () => {
  delete G.SpeechRecognition; delete G.webkitSpeechRecognition;
  assert.equal(webSpeechStt.available(), false);
  assert.throws(() => webSpeechStt.start({ lang: "es-PE", continuous: false }, { onFinal() {}, onError() {}, onEnd() {} }));
});

test("STT no continuo: entrega UNA cadena con todo lo dicho; configura idioma y sin parciales", () => {
  G.webkitSpeechRecognition = FakeRec;
  assert.equal(webSpeechStt.available(), true);
  const got: string[] = []; let ended = 0;
  const s = webSpeechStt.start({ lang: "es-PE", continuous: false }, { onFinal: (t) => got.push(t), onError() {}, onEnd: () => ended++ });
  const r = FakeRec.last;
  assert.deepEqual([r.lang, r.continuous, r.interimResults, r.started], ["es-PE", false, false, true]);
  r.onresult!({ resultIndex: 0, results: [res("simula"), res("un huayco")] });
  assert.deepEqual(got, ["simula un huayco"]);
  r.onend!(); assert.equal(ended, 1);
  s.stop(); s.abort(); assert.deepEqual([r.stopped, r.aborted], [true, true]);
});

test("STT continuo: cada frase FINAL por separado, desde resultIndex, ignorando las provisionales", () => {
  G.SpeechRecognition = FakeRec;
  const got: string[] = [];
  webSpeechStt.start({ lang: "es-PE", continuous: true }, { onFinal: (t) => got.push(t), onError() {}, onEnd() {} });
  const r = FakeRec.last;
  r.onresult!({ resultIndex: 1, results: [res("ya dicha"), res("neuro explícame esto"), res("parcial", false)] });
  assert.deepEqual(got, ["neuro explícame esto"]);
});

test("STT reenvía los errores tal cual (not-allowed = sin permiso de micrófono)", () => {
  G.SpeechRecognition = FakeRec;
  const errs: string[] = [];
  webSpeechStt.start({ lang: "es-PE", continuous: false }, { onFinal() {}, onError: (c) => errs.push(c), onEnd() {} });
  FakeRec.last.onerror!({ error: "not-allowed" });
  assert.deepEqual(errs, ["not-allowed"]);
});

class FakeUtt {
  voice: unknown = null; lang = ""; volume = 1; rate = 1;
  onstart: (() => void) | null = null; onboundary: (() => void) | null = null; onend: (() => void) | null = null; onerror: ((e: unknown) => void) | null = null;
  text: string;
  constructor(text: string) { this.text = text; FakeUtt.last = this; }
  static last: FakeUtt;
}
function fakeSynth() {
  const log: string[] = [];
  return {
    log, voices: [{ voiceURI: "v-es", name: "Sabina", lang: "es-MX", localService: true }, { voiceURI: "v-en", name: "Zira", lang: "en-US", localService: true },
      { voiceURI: "v-es2", name: "Google español", lang: "es-ES", localService: false }],
    getVoices() { return this.voices; }, cancel() { log.push("cancel"); }, speak(u: FakeUtt) { log.push("speak:" + u.text); },
  };
}

test("TTS: voces filtradas por idioma, y sin síntesis queda no disponible", () => {
  delete G.speechSynthesis; delete G.SpeechSynthesisUtterance;
  assert.equal(browserTts.available(), false);
  G.speechSynthesis = fakeSynth(); G.SpeechSynthesisUtterance = FakeUtt;
  assert.equal(browserTts.available(), true);
  assert.deepEqual(browserTts.voices("es-PE").map((v) => v.id), ["v-es", "v-es2"]);
  assert.equal(browserTts.voices("es-PE")[1].local, false);
});

test("TTS: configura idioma, volumen, ritmo y voz; avisa inicio, palabras y fin; cancelar corta", () => {
  const synth = fakeSynth(); G.speechSynthesis = synth; G.SpeechSynthesisUtterance = FakeUtt;
  const ev: string[] = [];
  const h = browserTts.speak("hola", { lang: "es-PE", volume: 0.5, rate: 1.1, voiceId: "v-es2" },
    { onStart: () => ev.push("start"), onBoundary: () => ev.push("word"), onEnd: () => ev.push("end") });
  const u = FakeUtt.last;
  assert.deepEqual([u.lang, u.volume, u.rate, (u.voice as { name: string }).name], ["es-PE", 0.5, 1.1, "Google español"]);
  assert.deepEqual(synth.log, ["cancel", "speak:hola"]);     // corta lo anterior antes de hablar
  u.onstart!(); u.onboundary!(); u.onboundary!(); u.onend!();
  assert.deepEqual(ev, ["start", "word", "word", "end"]);
  h.cancel(); assert.equal(synth.log.at(-1), "cancel");
});

test("TTS: un error avisa y SIEMPRE cierra con onEnd (el asistente nunca se queda «respondiendo»)", () => {
  G.speechSynthesis = fakeSynth(); G.SpeechSynthesisUtterance = FakeUtt;
  const ev: string[] = [];
  browserTts.speak("x", { lang: "es-PE", volume: 1 }, { onEnd: () => ev.push("end"), onError: (c) => ev.push("err:" + c) });
  FakeUtt.last.onerror!({ error: "synthesis-failed" });
  assert.deepEqual(ev, ["err:synthesis-failed", "end"]);
});

test("registro: usa el guardado si existe y está disponible; si no, el primero disponible; rechaza ids desconocidos", () => {
  const mk = (id: string, ok: boolean) => ({ id, label: id, kind: "local" as const, privacy: "", available: () => ok, voices: () => [], speak: () => ({ cancel() {} }) });
  const mkStt = (id: string, ok: boolean) => ({ id, label: id, kind: "local" as const, privacy: "", available: () => ok, start: () => ({ stop() {}, abort() {} }) });
  const mem = new Map<string, string>();
  const store = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
  const reg = createVoiceRegistry([mkStt("a", false), mkStt("b", true), mkStt("c", true)], [mk("t1", true), mk("t2", true)], () => store);
  assert.equal(reg.getStt().id, "b");                        // «a» no está disponible
  assert.equal(reg.selectStt("c"), true); assert.equal(reg.getStt().id, "c");
  assert.equal(reg.selectStt("zzz"), false); assert.equal(reg.getStt().id, "c");
  reg.selectTts("t2"); assert.equal(reg.getTts().id, "t2");
  mem.set("neurovoice_tts", "ya-no-existe"); assert.equal(reg.getTts().id, "t1");
  const broken = createVoiceRegistry([mkStt("b", true)], [mk("t1", true)], () => { throw new Error("sin almacenamiento"); });
  assert.equal(broken.getStt().id, "b");                     // sin almacenamiento: valores por defecto
});

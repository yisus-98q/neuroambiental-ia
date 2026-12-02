import { useEffect, useRef, useState, type FormEvent } from "react";
import { activeContext } from "../services/activeContext";
import { post } from "../services/api";
import { loadResearch } from "../services/research";
import { Icon } from "./Icon";
import { VoiceSphere } from "./VoiceSphere";

/* Asistente flotante NEUROVOICE IA (Fase 5 de NEUROAMBIENTAL IA 2.0).
   - Responde con DATOS REALES del servidor (/api/neurovoice/chat); nunca genera cifras en el navegador.
   - Contexto: envía el módulo de la pantalla actual para resolver «explícame esto».
   - Voz: reconocimiento Web Speech (el audio va a Google: requiere consentimiento explícito por sesión)
     y síntesis local del navegador (voz automática del sistema; nunca la voz del usuario).
   - Idiomas: las respuestas se generan en español. Inglés y portugués solo para reconocimiento/síntesis
     (NO probados); quechua y aimara no tienen voz disponible en el navegador. */

interface RecEvent { resultIndex: number; results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }
interface Rec {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: RecEvent) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type RecCtor = new () => Rec;
const getRec = (): RecCtor | null => {
  const w = window as unknown as { SpeechRecognition?: RecCtor; webkitSpeechRecognition?: RecCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
};

const CONSENT_KEY = "neurovoice_asr_consent";   // el mismo que la página NEUROVOICE
const LANGS = [
  { code: "es-PE", label: "Español (Perú)", ok: true },
  { code: "es-ES", label: "Español (España)", ok: true },
  { code: "en-US", label: "English (no probado)", ok: true },
  { code: "pt-BR", label: "Português (no probado)", ok: true },
  { code: "qu", label: "Quechua (sin voz disponible)", ok: false },
  { code: "ay", label: "Aimara (sin voz disponible)", ok: false },
];
type State = "inactivo" | "escuchando" | "procesando" | "respondiendo" | "confirmar";
const STATE_LABEL: Record<State, string> = { inactivo: "Listo", escuchando: "Escuchando…", procesando: "Interpretando y ejecutando…",
  respondiendo: "Respondiendo…", confirmar: "Esperando su confirmación" };
interface Step { n: number; texto: string; herramienta: string; estado: string; confianza: number; respuesta: string | null; delegado?: boolean }
interface AgentOut { estado: string; reply: string; pasos: Step[]; accion: { tipo: string; ruta?: string } | null;
  pendiente?: { id: string; herramienta: string }; ok?: boolean; conversation_id?: string }
interface Msg { role: "usuario" | "asistente"; content: string; pasos?: Step[]; estado?: string }
const STEP_LABEL: Record<string, string> = { COMPLETED: "hecho", FAILED: "falló", DENIED: "sin permiso", WAITING_CONFIRMATION: "confirmar",
  WAITING: "en espera", CANCELLED: "cancelado", PLANNED: "planificado", EXECUTING: "ejecutando" };
// Palabra de activación: «NEURO, …» (también «oye neuro», «neuro voice»; «nero» por errores del reconocedor).
const WAKE = /^(?:oye |hey |ok )?(?:neuro ?voice|neurovoice|neuro|nero)(?![a-záéíóúñ])[\s,.:;]*/i;
// Respuestas de confirmación: palabra completa (evita que «nota…» o «para…» cuenten como «no»).
const YES = /^(si|sí|confirmo|confirmar|hazlo|adelante|ok|dale|de acuerdo)(?![a-záéíóúñ])/i;
const NO = /^(no|cancela|cancelar|detente|olvidalo|olvídalo)(?![a-záéíóúñ])/i;

export function moduleFromRoute(route: string): string | null {
  if (route.startsWith("/modulo/")) return route.slice("/modulo/".length);
  const map: Record<string, string> = { "/neurodata": "neurodata", "/neurotraining": "neurotraining",
    "/neurovoice": "neurovoice", "/alertas": "alerts", "/simulador": "simulator" };
  return map[route] ?? null;
}

export function FloatingAssistant({ route }: { route: string }) {
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [state, setState] = useState<State>("inactivo");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [convId, setConvId] = useState<string | null>(null);   // el servidor guarda la conversación y recuerda los últimos mensajes
  const [always, setAlways] = useState(() => { try { return sessionStorage.getItem("neurovoice_always") === "si"; } catch { return false; } });
  const [awake, setAwake] = useState(false);
  const contRef = useRef<Rec | null>(null);
  const startRef = useRef<(() => void) | null>(null);
  const speakingRef = useRef(false);
  const awaitRef = useRef(0);
  const heardRef = useRef<(t: string) => void>(() => {});
  const [lang, setLang] = useState("es-PE");
  const [voiceOn, setVoiceOn] = useState(true);
  const [volume, setVolume] = useState(0.9);
  const [consent, setConsent] = useState(() => { try { return sessionStorage.getItem(CONSENT_KEY) === "si"; } catch { return false; } });
  const [hint, setHint] = useState(() => { try { return sessionStorage.getItem("neurovoice_hint") === "no"; } catch { return false; } });
  const dismissHint = () => { setHint(true); try { sessionStorage.setItem("neurovoice_hint", "no"); } catch { /* opcional */ } };
  const recRef = useRef<Rec | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const Ctor = getRec();
  const tts = typeof window !== "undefined" && "speechSynthesis" in window;
  const ctx = moduleFromRoute(route);
  const langOk = LANGS.find((l) => l.code === lang)?.ok ?? false;

  useEffect(() => () => { recRef.current?.abort(); if (tts) window.speechSynthesis.cancel(); }, [tts]);
  useEffect(() => { bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight }); }, [msgs, state]);

  function speak(content: string, after: State = "inactivo") {
    if (!tts || !voiceOn || !langOk) { setState(after); return; }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(content);
    u.lang = lang; u.volume = volume;
    speakingRef.current = true;
    contRef.current?.abort();                     // no escucharse a sí mismo
    const done = () => { speakingRef.current = false; setState(after); startRef.current?.(); };
    u.onend = done; u.onerror = done;
    setState("respondiendo");
    window.speechSynthesis.speak(u);
  }

  function handle(r: AgentOut) {
    if (r.conversation_id) setConvId(r.conversation_id);
    setMsgs((m) => [...m, { role: "asistente", content: r.reply, pasos: r.pasos, estado: r.estado }]);
    if (r.accion?.tipo === "navegar" && r.accion.ruta) window.location.hash = `#${r.accion.ruta}`;
    if (r.pasos?.some((p) => p.herramienta === "modo_investigacion" && p.estado === "COMPLETED")) void loadResearch(true);
    setPending(r.pendiente?.id ?? null);
    if (r.pendiente) { setState("confirmar"); speak(r.reply, "confirmar"); } else speak(r.reply);
  }

  async function decide(accept: boolean) {
    if (!pending) return;
    const id = pending;
    setPending(null); setState("procesando"); setError(null);
    setMsgs((m) => [...m, { role: "usuario", content: accept ? "Confirmo" : "Cancelar" }]);
    try { handle(await post<AgentOut>("/api/neurovoice/agent/confirm", { id, aceptar: accept })); }
    catch (e) { setError((e as Error).message); setState("inactivo"); }
  }

  async function ask(message: string) {
    if (!message.trim()) return;
    if (pending && YES.test(message.trim())) { setText(""); return decide(true); }
    if (pending && NO.test(message.trim())) { setText(""); return decide(false); }
    setError(null); setMsgs((m) => [...m, { role: "usuario", content: message }]); setText(""); setState("procesando"); setPending(null);
    try {
      handle(await post<AgentOut>("/api/neurovoice/agent",
        { message, context_module: ctx, conversation_id: convId ?? undefined,
          context_ref: ctx === "simulator" ? activeContext.get() ?? undefined : undefined }));
    } catch (e) {
      const msg = (e as Error).message;
      if (/Conversación no encontrada/i.test(msg)) setConvId(null);   // caducó o no es suya: la próxima orden abre otra
      setError(msg); setState("inactivo");
    }
  }

  // Lo que oye la escucha continua: solo actúa con la palabra de activación (o tras decirla, o para confirmar).
  heardRef.current = (heard: string) => {
    const t = heard.trim();
    if (!t) return;
    const now = Date.now();
    const m = t.match(WAKE);
    if (m) {
      const cmd = t.slice(m[0].length).trim();
      setOpen(true);
      if (cmd) { setAwake(false); void ask(cmd); }
      else { awaitRef.current = now + 8000; setAwake(true); speak("Le escucho."); }
      return;
    }
    if (awaitRef.current > now) { awaitRef.current = 0; setAwake(false); void ask(t); return; }
    if (pending && (YES.test(t) || NO.test(t))) void ask(t);
  };

  useEffect(() => {
    try { sessionStorage.setItem("neurovoice_always", always ? "si" : "no"); } catch { /* opcional */ }
    if (!always || !consent || !Ctor || !langOk) { startRef.current = null; return; }
    let stopped = false;
    const start = () => {
      if (stopped || speakingRef.current || contRef.current) return;
      const rec = new Ctor();
      rec.lang = lang; rec.continuous = true; rec.interimResults = false;
      rec.onresult = (e) => {
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const r = e.results[i];
          if (r.isFinal) heardRef.current(r[0].transcript);
        }
      };
      rec.onerror = (e) => { if (e.error === "not-allowed") { setError("Permiso de micrófono denegado."); setAlways(false); } };
      rec.onend = () => { contRef.current = null; if (!stopped) window.setTimeout(start, 500); };
      contRef.current = rec;
      try { rec.start(); } catch { contRef.current = null; }
    };
    startRef.current = start;
    start();
    return () => { stopped = true; startRef.current = null; contRef.current?.abort(); contRef.current = null; };
  }, [always, consent, Ctor, langOk, lang]);

  function listen() {
    if (!Ctor || !consent || !langOk) return;
    const rec = new Ctor();
    rec.lang = lang; rec.interimResults = false; rec.continuous = false;
    rec.onresult = (e) => { const t = Array.from(e.results).map((r) => r[0].transcript).join(" "); ask(t); };
    rec.onerror = (e) => { setError(e.error === "not-allowed" ? "Permiso de micrófono denegado." : `Reconocimiento: ${e.error}`); setState("inactivo"); };
    rec.onend = () => setState((s) => (s === "escuchando" ? "inactivo" : s));
    recRef.current = rec; setState("escuchando"); rec.start();
  }

  function giveConsent() {
    try { sessionStorage.setItem(CONSENT_KEY, "si"); } catch { /* solo para esta vista */ }
    setConsent(true);
  }

  const submit = (e: FormEvent) => { e.preventDefault(); ask(text); };

  return (
    <>
      {open && (
        <section className="assistant-panel" role="dialog" aria-label="Asistente NEUROVOICE IA">
          <div className="assistant-head">
            <div className="assistant-head-title">
              <VoiceSphere state={state} size={38} />
              <div>
              <strong style={{ color: "var(--text-strong)" }}>NEUROVOICE IA</strong>
              <div className="assistant-state" aria-live="polite">
                {state === "escuchando" || state === "respondiendo" ? <span className="wave" aria-hidden><i /><i /><i /><i /><i /></span>
                  : state === "procesando" ? <span className="spinner" aria-hidden /> : <span className="pulse-dot" aria-hidden />}
                {STATE_LABEL[state]}{ctx ? ` · contexto: ${ctx}` : ""}
              </div>
              </div>
            </div>
            <div className="row" style={{ gap: 4, flexWrap: "nowrap" }}>
              {msgs.length > 0 && <button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={() => { setMsgs([]); setConvId(null); setPending(null); setError(null); }}
                title="Empieza una conversación nueva: el asistente olvida lo anterior de esta charla (no borra la memoria de proyecto)">Nueva</button>}
              <button className="btn btn-ghost btn-icon" onClick={() => setOpen(false)} aria-label="Cerrar asistente"><Icon name="close" /></button>
            </div>
          </div>
          <div className="assistant-body" ref={bodyRef}>
            {msgs.length === 0 && (
              <p className="small muted" style={{ margin: 0 }}>Pregunte por alertas, datasets, modelos, validaciones o el módulo que está viendo
                («explícame esto»). Respondo solo con datos registrados en el sistema; si no hay datos, lo digo.</p>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`msg ${m.role === "usuario" ? "msg-user" : "msg-bot"}`}>
                {m.content}
                {m.pasos && (m.pasos.length > 1 || m.pasos.some((p) => !p.delegado)) && (
                  <details className="agent-plan" open={m.pasos.length > 1}>
                    <summary>Plan · {m.pasos.length} paso{m.pasos.length > 1 ? "s" : ""} · {m.estado}</summary>
                    <ol>{m.pasos.map((p) => (
                      <li key={p.n}><span className={`step-dot s-${p.estado.toLowerCase()}`} />
                        <span className="step-tool">{p.herramienta.replaceAll("_", " ")}</span>
                        <span className="step-state">{STEP_LABEL[p.estado] ?? p.estado}</span>
                        <span className="step-conf" title="Confianza de la red neuronal">{Math.round(p.confianza * 100)}%</span></li>
                    ))}</ol>
                  </details>
                )}
              </div>
            ))}
            {pending && (
              <div className="agent-confirm" role="group" aria-label="Confirmar acción">
                <button className="btn" onClick={() => decide(true)}>Confirmar</button>
                <button className="btn btn-ghost" onClick={() => decide(false)}>Cancelar</button>
                <span className="small muted">o diga «sí» / «no»</span>
              </div>
            )}
            {error && <p className="error" style={{ margin: 0 }}>{error}</p>}
          </div>
          <div className="assistant-foot">
            <form className="row" onSubmit={submit} style={{ flexWrap: "nowrap" }}>
              <input aria-label="Escriba su consulta" value={text} onChange={(e) => setText(e.target.value)} placeholder="Escriba su consulta…" style={{ flex: 1, minWidth: 0 }} />
              <button className="btn btn-icon" disabled={!text.trim() || state === "procesando"} aria-label="Enviar"><Icon name="send" /></button>
              <button type="button" className="btn btn-icon btn-green" onClick={listen} disabled={!Ctor || !consent || !langOk || state !== "inactivo" || always}
                aria-label="Hablar" data-tip={!Ctor ? "Su navegador no tiene reconocimiento de voz" : !consent ? "Primero autorice el micrófono" : "Hablar"}><Icon name="mic" /></button>
            </form>
            {!consent && Ctor && (
              <div className="notice notice-info small">El reconocimiento de voz del navegador envía el audio a Google. ¿Lo autoriza para esta sesión?
                {" "}<button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={giveConsent}>Autorizar micrófono</button></div>
            )}
            {consent && Ctor && (
              <label className="switch small" title="Escucha mientras esta pestaña está abierta y solo actúa cuando oye «NEURO». El audio lo procesa el reconocedor del navegador.">
                <input type="checkbox" checked={always} onChange={(e) => setAlways(e.target.checked)} />
                Escucha activa: diga «NEURO, …» {always && <span className="always-dot" aria-label="escuchando" />}{awake && <strong> · le escucho</strong>}
              </label>
            )}
            <div className="row" style={{ justifyContent: "space-between" }}>
              <label className="switch"><input type="checkbox" checked={voiceOn} onChange={(e) => { setVoiceOn(e.target.checked); if (!e.target.checked && tts) window.speechSynthesis.cancel(); }} /> Voz</label>
              <label className="row small" style={{ gap: 6 }}><Icon name={voiceOn ? "volume" : "mute"} size={16} />
                <input type="range" min={0} max={1} step={0.05} value={volume} onChange={(e) => setVolume(Number(e.target.value))} aria-label="Volumen" style={{ width: 80 }} /></label>
              <select aria-label="Idioma de voz" value={lang} onChange={(e) => setLang(e.target.value)} style={{ maxWidth: 170, padding: "4px 8px" }}>
                {LANGS.map((l) => <option key={l.code} value={l.code} disabled={!l.ok}>{l.label}</option>)}
              </select>
            </div>
            <p className="small muted" style={{ margin: 0 }}>Respuestas en español generadas con datos reales. Historial completo en <a href="#/neurovoice">NEUROVOICE</a>.</p>
          </div>
        </section>
      )}
      {!open && !hint && <div className="voice-hint" role="note">¿En qué puedo ayudarte?
        <button onClick={dismissHint} aria-label="Ocultar sugerencia"><Icon name="close" size={12} /></button></div>}
      <button className={`assistant-fab voice-pill${state === "escuchando" || awake ? " listening" : ""}${open ? " is-open" : ""}${always ? " always" : ""}`}
        title={always ? "Escucha activa: diga «NEURO, …»" : undefined}
        onClick={() => setOpen((o) => !o)}
        aria-label={open ? "Cerrar asistente NEUROVOICE" : "Abrir asistente NEUROVOICE"} aria-expanded={open}>
        <span className="voice-orb">{open ? <Icon name="close" /> : <VoiceSphere state={state} size={40} />}</span>
        <span className={`voice-wave${state === "escuchando" || state === "respondiendo" ? " live" : ""}`} aria-hidden>
          <i /><i /><i /><i /><i /><i /><i /><i /><i />
        </span>
      </button>
    </>
  );
}

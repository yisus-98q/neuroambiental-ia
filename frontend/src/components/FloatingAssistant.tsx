import { useEffect, useRef, useState, type FormEvent } from "react";
import { activeContext } from "../services/activeContext";
import { apiBlobUrl, post } from "../services/api";
import { loadResearch } from "../services/research";
import { Icon } from "./Icon";
import { AssistantSphere } from "./assistant/AssistantSphere";
import { cssFallbackState, deriveSphereState, OUTCOME_MS, STATE_LABEL as SPHERE_LABEL, type Outcome } from "./assistant/sphereStates";
import { probePiper, voice, type SttSession, type TtsHandle } from "./assistant/voice";
import { VoiceSphere } from "./VoiceSphere";

/* Asistente flotante NEUROVOICE IA (Fase 5 de NEUROAMBIENTAL IA 2.0).
   - Responde con DATOS REALES del servidor (/api/neurovoice/chat); nunca genera cifras en el navegador.
   - Contexto: envía el módulo de la pantalla actual para resolver «explícame esto».
   - Voz: reconocimiento Web Speech (el audio va a Google: requiere consentimiento explícito por sesión)
     y síntesis local del navegador (voz automática del sistema; nunca la voz del usuario).
   - Idiomas: las respuestas se generan en español. Inglés y portugués solo para reconocimiento/síntesis
     (NO probados); quechua y aimara no tienen voz disponible en el navegador. */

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
interface Step { n: number; texto: string; herramienta: string; estado: string; confianza: number; respuesta: string | null; delegado?: boolean }
interface DownloadFile { ruta: string; nombre: string; etiqueta: string }
interface AgentOut { estado: string; reply: string; pasos: Step[]; accion: { tipo: string; ruta?: string; archivos?: DownloadFile[] } | null;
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
  // la ampliación pide que la esfera aparezca al centro al entrar; solo la primera vez por sesión del navegador
  const [open, setOpen] = useState(() => { try { return sessionStorage.getItem("neurovoice_visto") === null; } catch { return false; } });
  useEffect(() => { try { sessionStorage.setItem("neurovoice_visto", "si"); } catch { /* sin almacenamiento: se queda como está */ } }, []);
  useEffect(() => { void probePiper(); }, []);   // ya hay sesión: ¿el backend tiene la voz Piper?
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [state, setState] = useState<State>("inactivo");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [convId, setConvId] = useState<string | null>(null);   // el servidor guarda la conversación y recuerda los últimos mensajes
  const [always, setAlways] = useState(() => { try { return sessionStorage.getItem("neurovoice_always") === "si"; } catch { return false; } });
  const [awake, setAwake] = useState(false);
  const [view, setView] = useState<"esfera" | "panel">("esfera");    // esfera central (por defecto) o panel con historial
  const [files, setFiles] = useState<DownloadFile[]>([]);            // archivos que el asistente dejó listos (informe, exportación)
  const [executing, setExecuting] = useState(false);                  // una acción confirmada se está ejecutando en el servidor
  const [waitingSince, setWaitingSince] = useState<number | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [outcome, setOutcome] = useState<Outcome>(null);
  const [stageSize, setStageSize] = useState(() => Math.round(Math.min(250, window.innerWidth * 0.6, window.innerHeight * 0.36)));
  const outcomeTimer = useRef<number | undefined>(undefined);
  const okPendingRef = useRef(false);
  const speechRef = useRef(0);                                        // anula el "fin" de una voz que ya fue reemplazada o cortada
  const reqRef = useRef(0);                                           // la respuesta de una solicitud interrumpida se descarta
  const levelRef = useRef(0);                                         // nivel de sonido real (0-1) para la esfera
  const contRef = useRef<SttSession | null>(null);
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
  const recRef = useRef<SttSession | null>(null);
  const ttsRef = useRef<TtsHandle | null>(null);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const stt = voice.getStt();                 // el núcleo solo conoce las interfaces SttProvider / TtsProvider (ver assistant/voice)
  const sttOk = stt.available();
  const ttsP = voice.getTts();
  const tts = ttsP.available();
  const ctx = moduleFromRoute(route);
  const langOk = LANGS.find((l) => l.code === lang)?.ok ?? false;

  const waitingMs = state === "procesando" && waitingSince ? now - waitingSince : 0;
  const sphere = deriveSphereState({ phase: state, executing, waitingMs, outcome });
  const busy = state === "procesando" || state === "respondiendo" || state === "escuchando";
  const flash = (o: Exclude<Outcome, null>) => {
    window.clearTimeout(outcomeTimer.current); setOutcome(o);
    outcomeTimer.current = window.setTimeout(() => setOutcome(null), OUTCOME_MS[o]);
  };
  const finishOk = () => { if (okPendingRef.current) { okPendingRef.current = false; flash("ok"); } };

  useEffect(() => () => { recRef.current?.abort(); window.clearTimeout(outcomeTimer.current); ttsRef.current?.cancel(); }, []);
  useEffect(() => {   // reloj solo mientras se espera al servidor: distingue "interpretando" de "consultando modelos"
    if (state !== "procesando") return;
    const id = window.setInterval(() => setNow(Date.now()), 300);
    return () => window.clearInterval(id);
  }, [state]);
  useEffect(() => {   // al hablar: cada palabra da un pulso (onboundary) que decae aqui
    if (state !== "respondiendo") return;
    const id = window.setInterval(() => { levelRef.current *= 0.8; }, 60);
    return () => { window.clearInterval(id); levelRef.current = 0; };
  }, [state]);
  useEffect(() => {   // al escuchar: nivel real del microfono (solo con consentimiento; sin permiso la esfera sigue sin nivel)
    if (!consent || (state !== "escuchando" && !awake) || !navigator.mediaDevices?.getUserMedia) return;
    let stop = false, ac: AudioContext | null = null, stream: MediaStream | null = null, timer = 0;
    navigator.mediaDevices.getUserMedia({ audio: true }).then((st) => {
      if (stop) { st.getTracks().forEach((t) => t.stop()); return; }
      stream = st; ac = new AudioContext();
      const an = ac.createAnalyser(); an.fftSize = 256; ac.createMediaStreamSource(st).connect(an);
      const buf = new Uint8Array(an.fftSize);
      timer = window.setInterval(() => {
        an.getByteTimeDomainData(buf); let sum = 0;
        for (const v of buf) sum += ((v - 128) / 128) ** 2;
        levelRef.current = Math.min(1, Math.sqrt(sum / buf.length) * 6);
      }, 50);
    }).catch(() => { /* sin permiso o sin microfono */ });
    return () => { stop = true; window.clearInterval(timer); stream?.getTracks().forEach((t) => t.stop()); void ac?.close(); levelRef.current = 0; };
  }, [consent, state, awake]);
  useEffect(() => {   // tamano de la esfera central segun la pantalla
    const on = () => setStageSize(Math.round(Math.min(250, window.innerWidth * 0.6, window.innerHeight * 0.36)));
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  useEffect(() => { bodyRef.current?.scrollTo({ top: bodyRef.current.scrollHeight }); }, [msgs, state]);

  /** Corta la voz en curso sin que su callback de fin pise el estado actual. */
  function silence() {
    speechRef.current++;
    ttsRef.current?.cancel(); ttsRef.current = null;
    speakingRef.current = false;
  }

  function speak(content: string, after: State = "inactivo") {
    if (!tts || !voiceOn || !langOk) { setState(after); finishOk(); return; }
    const sid = ++speechRef.current;
    speakingRef.current = true;
    contRef.current?.abort();                     // no escucharse a sí mismo
    const done = () => { if (sid !== speechRef.current) return; speakingRef.current = false; ttsRef.current = null; setState(after); finishOk(); startRef.current?.(); };
    setState("respondiendo");
    try {
      ttsRef.current = ttsP.speak(content, { lang, volume }, { onBoundary: () => { levelRef.current = 1; }, onEnd: done });
    } catch { done(); }                           // si el proveedor falla al arrancar, no se queda «respondiendo»
  }

  function handle(r: AgentOut) {
    if (r.conversation_id) setConvId(r.conversation_id);
    setFiles(r.accion?.tipo === "descargar" ? r.accion.archivos ?? [] : []);
    if (r.estado === "CANCELLED") flash("interrumpido");
    else if (r.estado === "FAILED" || r.ok === false) flash("error");
    else if (!r.pendiente) okPendingRef.current = true;     // "completado" se muestra cuando termina de hablar
    setMsgs((m) => [...m, { role: "asistente", content: r.reply, pasos: r.pasos, estado: r.estado }]);
    if (r.accion?.tipo === "navegar" && r.accion.ruta) {
      if (r.accion.ruta === "/neurosim") { try { sessionStorage.setItem("neurosim_autoload", "1"); } catch { /* opcional */ } }
      window.location.hash = `#${r.accion.ruta}`;
      setOpen(false);          // se minimiza para dejar ver lo que se abrió; la respuesta se sigue diciendo y el historial se conserva
    }
    if (r.pasos?.some((p) => p.herramienta === "modo_investigacion" && p.estado === "COMPLETED")) void loadResearch(true);
    setPending(r.pendiente?.id ?? null);
    if (r.pendiente) { setState("confirmar"); speak(r.reply, "confirmar"); } else speak(r.reply);
  }

  async function decide(accept: boolean) {
    if (!pending) return;
    const id = pending, req = ++reqRef.current;
    silence(); startRef.current?.();
    setPending(null); setState("procesando"); setWaitingSince(Date.now()); setExecuting(accept); setError(null);
    setMsgs((m) => [...m, { role: "usuario", content: accept ? "Confirmo" : "Cancelar" }]);
    try {
      const r = await post<AgentOut>("/api/neurovoice/agent/confirm", { id, aceptar: accept });
      if (req === reqRef.current) handle(r);
    } catch (e) {
      if (req === reqRef.current) { setError((e as Error).message); setState("inactivo"); flash("error"); }
    } finally { if (req === reqRef.current) setExecuting(false); }
  }

  /** Descarga con la sesión del usuario; solo ocurre cuando la persona pulsa el botón. */
  async function download(f: DownloadFile) {
    try {
      const url = await apiBlobUrl(f.ruta);
      const a = document.createElement("a");
      a.href = url; a.download = f.nombre; document.body.appendChild(a); a.click(); a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch (e) { setError((e as Error).message); }
  }

  /** Corta lo que este pasando: voz, escucha y espera. La respuesta que llegue despues se descarta. */
  function interrupt() {
    reqRef.current++;
    okPendingRef.current = false;
    silence(); recRef.current?.abort();
    setExecuting(false); setState("inactivo"); flash("interrumpido");
    startRef.current?.();
  }

  async function ask(message: string) {
    if (!message.trim()) return;
    if (pending && YES.test(message.trim())) { setText(""); return decide(true); }
    if (pending && NO.test(message.trim())) { setText(""); return decide(false); }
    const req = ++reqRef.current;
    silence(); startRef.current?.();
    setError(null); setMsgs((m) => [...m, { role: "usuario", content: message }]); setText(""); setState("procesando");
    setWaitingSince(Date.now()); setExecuting(false); setPending(null);
    try {
      const r = await post<AgentOut>("/api/neurovoice/agent",
        { message, context_module: ctx, conversation_id: convId ?? undefined,
          context_ref: ctx === "simulator" ? activeContext.get() ?? undefined : undefined });
      if (req === reqRef.current) handle(r);
    } catch (e) {
      if (req !== reqRef.current) return;
      const msg = (e as Error).message;
      if (/Conversación no encontrada/i.test(msg)) setConvId(null);   // caducó o no es suya: la próxima orden abre otra
      setError(msg); setState("inactivo"); flash("error");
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
    if (!always || !consent || !sttOk || !langOk) { startRef.current = null; return; }
    let stopped = false;
    const start = () => {
      if (stopped || speakingRef.current || contRef.current) return;
      try {
        contRef.current = stt.start({ lang, continuous: true }, {
          onFinal: (t) => heardRef.current(t),
          onError: (code) => { if (code === "not-allowed") { setError("Permiso de micrófono denegado."); setAlways(false); } },
          onEnd: () => { contRef.current = null; if (!stopped) window.setTimeout(start, 500); },
        });
      } catch { contRef.current = null; }
    };
    startRef.current = start;
    start();
    return () => { stopped = true; startRef.current = null; contRef.current?.abort(); contRef.current = null; };
  }, [always, consent, stt, sttOk, langOk, lang]);

  function listen() {
    if (!sttOk || !consent || !langOk) return;
    try {
      recRef.current = stt.start({ lang, continuous: false }, {
        onFinal: (t) => { void ask(t); },
        onError: (code) => { setError(code === "not-allowed" ? "Permiso de micrófono denegado." : `Reconocimiento: ${code}`); setState("inactivo"); },
        onEnd: () => setState((st) => (st === "escuchando" ? "inactivo" : st)),
      });
      setState("escuchando");
    } catch (e) { setError((e as Error).message); setState("inactivo"); }
  }

  function giveConsent() {
    try { sessionStorage.setItem(CONSENT_KEY, "si"); } catch { /* solo para esta vista */ }
    setConsent(true);
  }

  const submit = (e: FormEvent) => { e.preventDefault(); ask(text); };
  const lastBot = [...msgs].reverse().find((m) => m.role === "asistente");
  /** Clic o teclado sobre la esfera: hablar, dejar de hablar o interrumpir segun lo que este pasando. */
  function onSphere() {
    if (state === "inactivo") listen();
    else if (state === "escuchando") recRef.current?.stop();
    else interrupt();
  }

  return (
    <>
      {open && view === "esfera" && (
        <div className="assistant-stage" onKeyDown={(e) => { if (e.key === "Escape") setOpen(false); }}>
          <section className="stage-card" role="dialog" aria-label="Asistente NEUROVOICE IA">
            <div className="stage-top">
              <strong style={{ color: "var(--text-strong)" }}>NEUROVOICE IA</strong>
              <div className="row head-actions" style={{ gap: 4 }}>
                <button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={() => setView("panel")}
                  title="Abre el historial completo de la conversación">Expandir</button>
                <button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={() => setOpen(false)}
                  title="Se reduce al botón; lo que esté en curso continúa">Minimizar</button>
                <button className="btn btn-ghost btn-icon" onClick={() => { if (busy) interrupt(); setOpen(false); }}
                  aria-label="Cerrar asistente" title="Cierra y detiene lo que esté en curso"><Icon name="close" /></button>
              </div>
            </div>
            <AssistantSphere state={sphere} size={stageSize} levelRef={levelRef} onActivate={onSphere}
              title="Esfera del asistente (clic o Enter: hablar o interrumpir)" />
            <div className="stage-status" aria-live="polite">{SPHERE_LABEL[sphere]}{ctx ? ` · contexto: ${ctx}` : ""}</div>
            {lastBot && <div className="stage-reply">{lastBot.content}</div>}
            {files.length > 0 && (
              <div className="row" role="group" aria-label="Archivos listos para descargar" style={{ flexWrap: "wrap", gap: 6 }}>
                {files.map((f) => <button key={f.ruta} className="btn btn-ghost" onClick={() => download(f)}>{f.etiqueta}</button>)}
              </div>
            )}
            {pending && (
              <div className="agent-confirm" role="group" aria-label="Confirmar acción">
                <button className="btn" onClick={() => decide(true)}>Confirmar</button>
                <button className="btn btn-ghost" onClick={() => decide(false)}>Cancelar</button>
                <span className="small muted">o diga «sí» / «no»</span>
              </div>
            )}
            {error && <p className="error" style={{ margin: 0 }}>{error}</p>}
            <form className="row" onSubmit={submit} style={{ flexWrap: "nowrap", width: "100%" }}>
              <input aria-label="Escriba su consulta" value={text} onChange={(e) => setText(e.target.value)} placeholder="Escriba su consulta…" style={{ flex: 1, minWidth: 0 }} />
              <button className="btn btn-icon" disabled={!text.trim() || state === "procesando"} aria-label="Enviar"><Icon name="send" /></button>
              <button type="button" className="btn btn-icon btn-green" onClick={listen} disabled={!sttOk || !consent || !langOk || state !== "inactivo" || always}
                aria-label="Hablar" data-tip={!sttOk ? "Su navegador no tiene reconocimiento de voz" : !consent ? "Primero autorice el micrófono" : "Hablar"}><Icon name="mic" /></button>
              {busy && <button type="button" className="btn btn-ghost" onClick={interrupt} title="Detiene la voz, la escucha o la espera">Detener</button>}
            </form>
            {!consent && sttOk && (
              <div className="notice notice-info small">El reconocimiento de voz del navegador envía el audio a Google. ¿Lo autoriza para esta sesión?
                {" "}<button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={giveConsent}>Autorizar micrófono</button></div>
            )}
          </section>
        </div>
      )}
      {open && view === "panel" && (
        <section className="assistant-panel" role="dialog" aria-label="Asistente NEUROVOICE IA">
          <div className="assistant-head">
            <div className="assistant-head-title">
              <AssistantSphere state={sphere} size={46} levelRef={levelRef} />
              <div>
              <strong style={{ color: "var(--text-strong)" }}>NEUROVOICE IA</strong>
              <div className="assistant-state" aria-live="polite">
                {state === "escuchando" || state === "respondiendo" ? <span className="wave" aria-hidden><i /><i /><i /><i /><i /></span>
                  : state === "procesando" ? <span className="spinner" aria-hidden /> : <span className="pulse-dot" aria-hidden />}
                {SPHERE_LABEL[sphere]}{ctx ? ` · contexto: ${ctx}` : ""}
              </div>
              </div>
            </div>
            <div className="row head-actions" style={{ gap: 4 }}>
              {busy && <button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={interrupt} title="Detiene la voz, la escucha o la espera">Detener</button>}
              <button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={() => setView("esfera")} title="Vuelve a la esfera central">Esfera</button>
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
            {files.length > 0 && (
              <div className="row" role="group" aria-label="Archivos listos para descargar" style={{ flexWrap: "wrap", gap: 6 }}>
                {files.map((f) => <button key={f.ruta} className="btn btn-ghost" onClick={() => download(f)}>{f.etiqueta}</button>)}
              </div>
            )}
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
              <button type="button" className="btn btn-icon btn-green" onClick={listen} disabled={!sttOk || !consent || !langOk || state !== "inactivo" || always}
                aria-label="Hablar" data-tip={!sttOk ? "Su navegador no tiene reconocimiento de voz" : !consent ? "Primero autorice el micrófono" : "Hablar"}><Icon name="mic" /></button>
            </form>
            {!consent && sttOk && (
              <div className="notice notice-info small">El reconocimiento de voz del navegador envía el audio a Google. ¿Lo autoriza para esta sesión?
                {" "}<button className="btn btn-ghost" style={{ padding: "3px 10px" }} onClick={giveConsent}>Autorizar micrófono</button></div>
            )}
            {consent && sttOk && (
              <label className="switch small" title="Escucha mientras esta pestaña está abierta y solo actúa cuando oye «NEURO». El audio lo procesa el reconocedor del navegador.">
                <input type="checkbox" checked={always} onChange={(e) => setAlways(e.target.checked)} />
                Escucha activa: diga «NEURO, …» {always && <span className="always-dot" aria-label="escuchando" />}{awake && <strong> · le escucho</strong>}
              </label>
            )}
            <div className="row" style={{ justifyContent: "space-between" }}>
              <label className="switch"><input type="checkbox" checked={voiceOn} onChange={(e) => { setVoiceOn(e.target.checked); if (!e.target.checked) ttsRef.current?.cancel(); }} /> Voz</label>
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
        <span className="voice-orb">{open ? <Icon name="close" /> : <VoiceSphere state={cssFallbackState(sphere)} size={40} />}</span>
        <span className={`voice-wave${state === "escuchando" || state === "respondiendo" ? " live" : ""}`} aria-hidden>
          <i /><i /><i /><i /><i /><i /><i /><i /><i />
        </span>
      </button>
    </>
  );
}

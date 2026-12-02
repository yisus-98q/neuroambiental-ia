import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { ErrorText, Loading, Notice } from "../components/Notice";
import type { HouseMark, Overlay, RouteMark, WorldData } from "../maps/NeurosimScene3D";
import {
  DAMAGE_COLORS, decodeU16, FS_CLASSES, FS_NONE, fsClass, fluidClasses, type Fluid, lodStride, MATERIAL_COLORS,
  ROUTE_COLORS, SAFE_COLOR, UNKNOWN_COLOR,
} from "../maps/neurosimPalette";
import { api, canWrite, post, session } from "../services/api";
import { usePrefs } from "../services/prefs";
import { useApi } from "../services/useApi";

const NeurosimScene3D = lazy(() => import("../maps/NeurosimScene3D"));

type Mode = "lluvia" | "aluvion" | "huayco" | "escenarios";
type View = "evolucion" | "maximo" | "estabilidad";
type Key = "A" | "B" | "C";
type Params = Record<string, number | string | boolean | null>;
interface Limits { n_max: number; min_max: number; frames_max: number }
interface Config {
  estado: string; perfil: string; parametros: Params; limites_perfil: Record<string, Limits>;
  eventos: { parametros: Params; limites_perfil: Record<string, Limits>; limitaciones: string[] };
  escenarios: { parametros: Params; nota: string; niveles_dano: string[]; aviso_viviendas: string };
}
interface Result {
  modelo: string; estado: string; procedencia: string; limitaciones: string[]; parametros: Params; n: number; celda_m: number;
  fotogramas: { tiempos_min: number[]; h_cm: string[] };
  serie: Record<string, number>[];
  maximos: { h_cm: string; v_cm_s: string; llegada_s?: string; presion_kpa?: string; nota: string };
  resumen: Record<string, number>; balance_masa: Record<string, number>; calculo: Record<string, number>;
  laguna?: Record<string, number>;
  estabilidad?: Record<string, number | string>;
  erosion?: Record<string, number | string>;
}
interface HouseRes {
  id: number; i: number; j: number; tipo: string; pisos: number; adultos: number; ninos: number; h_max_m: number;
  v_max_m_s: number; hv_max_m2_s: number; horas_con_agua_30cm: number; presion_kpa: number; nivel: number; dano_potencial: string;
}
interface RouteRes { id: number; grupo: string; estado: string; detalle: string; tiempo_min: number | null; ruta: number[][] }
interface ScenSummary {
  viviendas_por_dano: Record<string, number>; personas: Record<string, { total: number; a_salvo: number }>;
  hogares_que_llegan: number; hogares_atrapados: number; hogares_sin_ruta_a_tiempo: number;
  tiempo_evacuacion_mediana_min: number | null; tiempo_evacuacion_max_min: number | null;
}
interface ScenResult {
  tipo: string; estado: string; procedencia: string; nota: string; aviso_viviendas: string; fuentes_evacuacion: string;
  parametros: Record<string, number | string>;
  umbrales_personas: Record<string, number | Record<string, number>>; medidas_c: string;
  tipologias: { key: string; nombre: string; descripcion: string }[];
  zonas_seguras: Record<string, string>;
  simulaciones: Record<string, Result>;
  escenarios: Record<Key, { nombre: string; descripcion: string; simulacion: string; inicio_evacuacion_min: number;
    viviendas: HouseRes[]; rutas: RouteRes[]; resumen: ScenSummary }>;
}

const SIZES = [32, 64, 128, 256, 512];
const fmt = (x: number, d = 0) => x.toLocaleString("es-PE", { maximumFractionDigits: d });
const MODE_LABEL: Record<Mode, string> = {
  lluvia: "Lluvia y escorrentía", aluvion: "Aluvión (desborde de laguna)", huayco: "Huayco (deslizamientos por lluvia)",
  escenarios: "Escenarios A/B/C · viviendas y evacuación",
};
const LABEL: Record<string, string> = {
  h_max_m: "Profundidad máxima (m)", v_max_m_s: "Velocidad máxima (m/s)", area_inundada_10cm_m2: "Área con > 10 cm (m²)",
  fraccion_suelo_saturado: "Fracción de suelo saturado", volumen_inicial_m3: "Volumen inicial (m³)", presion_max_kpa: "Presión dinámica máx. (kPa)",
  area_afectada_m2: "Área afectada > 10 cm (m²)", alcance_filas: "Alcance (fila más al sur)",
  t_min: "t (min)", agua_m3: "Agua en superficie (m³)", volumen_m3: "Volumen en movimiento (m³)", salida_m3: "Salida acumulada (m³)",
  area_mojada_m2: "Área con > 5 cm (m²)", volumen_m3_laguna: "Volumen (m³)", profundidad_max_m: "Profundidad máx. (m)", celdas: "Celdas",
  saturacion_media: "Saturación media del suelo", celdas_inestables: "Celdas inestables (FS < 1)", celdas_margen_bajo: "Celdas con FS 1–1,3",
  volumen_movilizado_m3: "Volumen movilizado (m³)", modo_saturacion: "Saturación", erosionado_m3: "Erosionado (m³ de lecho)",
  depositado_m3: "Depositado (m³ de lecho)", en_suspension_solido_m3: "En suspensión (m³ sólido)", salida_solido_m3: "Sedimento que sale (m³ sólido)",
  socavacion_max_m: "Socavación máxima (m)", deposito_max_m: "Depósito máximo (m)", error_relativo_sedimento: "Error del balance de sedimento",
};
const HIDDEN = new Set(["fs_x100", "cicatriz_cm", "cambio_lecho_cm", "codificacion_cambio", "metodo"]);
const ROUTE_STATE: Record<string, string> = { llega: "Llega a zona segura", "no llega": "No llega a tiempo", atrapado: "Atrapado al iniciar" };

function KV({ data }: { data: Record<string, number | string> }) {
  return <ul className="small" style={{ paddingLeft: 18, margin: 0 }}>{Object.entries(data).filter(([k]) => !HIDDEN.has(k)).map(([k, v]) => (
    <li key={k}>{LABEL[k] ?? k}: <strong>{typeof v === "number" ? (Math.abs(v) < 1e-3 && v !== 0 ? v.toExponential(1) : fmt(v, 3)) : v}</strong></li>))}</ul>;
}

/** NEUROSIM · mundo de bloques: lluvia, aluvión, huayco y escenarios A/B/C calculados en el servidor y reproducidos en 3D. */
export function NeurosimLab() {
  const { perf } = usePrefs();
  const cfg = useApi<Config>("/api/neurosim/config");
  const [mode, setMode] = useState<Mode>("lluvia");
  const [n, setN] = useState(64);
  const [seed, setSeed] = useState(7);
  const world = useApi<WorldData>(`/api/neurosim/mundo?n=${n}&semilla=${seed}`);
  const [rainP, setRainP] = useState<Params>({});
  const [evP, setEvP] = useState<Params>({});
  const [scP, setScP] = useState<Params>({});
  const [single, setSingle] = useState<Result | null>(null);
  const [scen, setScen] = useState<ScenResult | null>(null);
  const [sel, setSel] = useState<Key>("A");
  const [showSafe, setShowSafe] = useState(true);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [view, setView] = useState<View>("evolucion");
  const [exag, setExag] = useState(5);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const raf = useRef(0);
  const pendingLoad = useRef<ScenResult | null>(null);                // resultado del asistente esperando a que el dominio coincida
  const canRun = canWrite(session.user());
  const scType = String(scP.tipo ?? "aluvion");
  const useRainLimits = mode === "lluvia" || (mode === "escenarios" && scType === "lluvia");
  const lim = cfg.data ? (useRainLimits ? cfg.data.limites_perfil : cfg.data.eventos.limites_perfil)[cfg.data.perfil] : null;
  const res: Result | null = mode === "escenarios" ? (scen ? scen.simulaciones[scen.escenarios[sel].simulacion] : null) : single;
  const cur = scen?.escenarios[sel] ?? null;

  useEffect(() => {
    if (!cfg.data) return;
    const { intensidad_mm_h, duracion_lluvia_min, duracion_total_min, hietograma, contorno } = cfg.data.parametros;
    setRainP({ intensidad_mm_h, duracion_lluvia_min, duracion_total_min, hietograma, contorno, fotogramas: 20 });
    const e = cfg.data.eventos.parametros;
    setEvP({ duracion_min: e.duracion_min, fotogramas: e.fotogramas, contorno: e.contorno, reologia: e.reologia, mu: e.mu, xi: e.xi,
      volumen_laguna_m3: e.volumen_laguna_m3, lluvia_mm_h: e.lluvia_mm_h, lluvia_h: e.lluvia_h, saturacion: null, erosion: false });
    const s = cfg.data.escenarios.parametros;
    setScP({ tipo: s.tipo, viviendas: s.viviendas, retraso_min: s.retraso_min, alerta_min: s.alerta_min,
      reforestacion_c: s.reforestacion_c, desague_c: s.desague_c, drenaje_c: s.drenaje_c });
  }, [cfg.data]);
  useEffect(() => { if (lim && n > lim.n_max) setN(lim.n_max); }, [lim, n]);
  useEffect(() => { setSingle(null); setScen(null); setPlaying(false); setFrame(0); setView("evolucion"); }, [n, seed, mode]);
  const show = (r: ScenResult) => { setScen(r); setSel("A"); setView("evolucion"); setFrame(0); setPlaying(true); };
  useEffect(() => {                                                    // tras cambiar dominio/modo, mostrar el resultado pendiente
    const r = pendingLoad.current;
    if (r && mode === "escenarios" && n === Number(r.parametros.n) && seed === Number(r.parametros.semilla)) { pendingLoad.current = null; show(r); }
  }, [n, seed, mode]); // eslint-disable-line react-hooks/exhaustive-deps
  /** Carga en 3D la última simulación A/B/C que ejecutó el asistente (los mismos números que le explicó). */
  async function loadFromAssistant() {
    setError(null);
    try {
      const r = await api<ScenResult>("/api/neurosim/asistente/ultimo");
      const p = r.parametros;
      setScP((prev) => ({ ...prev, tipo: String(r.tipo), viviendas: Number(p.viviendas), retraso_min: Number(p.retraso_min), alerta_min: Number(p.alerta_min) }));
      if (mode === "escenarios" && n === Number(p.n) && seed === Number(p.semilla)) show(r);
      else { pendingLoad.current = r; setMode("escenarios"); setN(Number(p.n)); setSeed(Number(p.semilla)); }
    } catch (e) { setError((e as Error).message); }
  }
  useEffect(() => {   // el asistente nos trajo aquí: esperar a la configuración por defecto para no pisar lo que cargamos
    if (!cfg.data) return;
    let flag = false;
    try { flag = sessionStorage.getItem("neurosim_autoload") === "1"; sessionStorage.removeItem("neurosim_autoload"); } catch { /* opcional */ }
    if (flag) void loadFromAssistant();
  }, [cfg.data]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {                                     // reloj de la animación (duración base: 10 s)
    if (!playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = Math.max(0, (now - last) / 1000); last = now;   // el primer fotograma puede traer una marca anterior a `last`: dt nunca es negativo
      setFrame((f) => { const nf = f + (dt * speed) / 10; if (nf >= 1) { setPlaying(false); return 1; } return nf; });
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, speed]);

  const frames = useMemo(() => res?.fotogramas.h_cm.map(decodeU16) ?? null, [res]);
  const hmax = useMemo(() => (res ? decodeU16(res.maximos.h_cm) : null), [res]);
  // Profundidad mostrada (m). Entre fotogramas se interpola SOLO para la vista; las cifras son las calculadas.
  const water = useMemo(() => {
    if (!frames || !hmax || view === "estabilidad") return null;
    if (view === "maximo") return Float32Array.from(hmax, (v) => v / 100);
    const tf = Math.min(1, Math.max(0, frame)) * (frames.length - 1), k = Math.max(0, Math.min(Math.floor(tf), frames.length - 2)), a = tf - k;
    const f0 = frames[k], f1 = frames[k + 1], out = new Float32Array(f0.length);
    for (let i = 0; i < f0.length; i++) out[i] = (f0[i] + (f1[i] - f0[i]) * a) / 100;
    return out;
  }, [frames, hmax, frame, view]);
  // Cambios del terreno calculados en el servidor: cicatriz del huayco y erosión/depósito del lecho
  const delta = useMemo(() => {
    if (!res) return null;
    if (typeof res.estabilidad?.cicatriz_cm === "string") return Float32Array.from(decodeU16(res.estabilidad.cicatriz_cm), (v) => -v / 100);
    if (typeof res.erosion?.cambio_lecho_cm === "string") return Float32Array.from(decodeU16(res.erosion.cambio_lecho_cm), (v) => (v - 32768) / 100);
    return null;
  }, [res]);
  const overlay = useMemo<Overlay | null>(() => {
    if (view === "estabilidad" && typeof res?.estabilidad?.fs_x100 === "string")
      return { cls: Uint8Array.from(decodeU16(res.estabilidad.fs_x100), (v) => fsClass(v / 100)), colors: FS_CLASSES.map((c) => c.color) };
    if (mode === "escenarios" && scen && cur && showSafe)
      return { cls: Uint8Array.from(decodeU16(scen.zonas_seguras[cur.simulacion]), (v) => (v ? 0 : FS_NONE)), colors: [SAFE_COLOR] };
    return null;
  }, [res, view, mode, scen, cur, showSafe]);
  const houseMarks = useMemo<HouseMark[] | null>(() => cur?.viviendas.map((h) => ({ i: h.i, j: h.j, pisos: h.pisos, nivel: h.nivel })) ?? null, [cur]);
  const routeMarks = useMemo<RouteMark[] | null>(() => cur?.rutas.filter((r) => r.ruta.length > 1).map((r) => ({ ruta: r.ruta, ok: r.estado === "llega" })) ?? null, [cur]);
  const fluid: Fluid = res?.parametros.reologia === "detritos" ? "detritos" : "agua";
  const tMin = res ? frame * res.fotogramas.tiempos_min[res.fotogramas.tiempos_min.length - 1] : 0;

  async function run() {
    setBusy(true); setError(null);
    try {
      if (mode === "escenarios") {
        const simulacion = scType === "lluvia" ? { ...rainP } : { ...evP, saturacion: scType === "huayco" ? evP.saturacion : null, erosion: false };
        const r = await post<ScenResult>("/api/neurosim/escenarios", { parametros: { ...scP, n, semilla: seed, simulacion } });
        setScen(r); setSel("A");
      } else {
        setSingle(mode === "lluvia"
          ? await post<Result>("/api/neurosim/lluvia", { parametros: { ...rainP, n, semilla: seed } })
          : await post<Result>("/api/neurosim/evento", { parametros: { ...evP, evento: mode, n, semilla: seed } }));
      }
      setView("evolucion"); setFrame(0); setPlaying(true);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const num = (p: Params, set: (x: Params) => void, k: string, label: string, step: number | "any" = 1) => (
    <div className="field" key={k}><label htmlFor={`ns-${k}`}>{label}</label>
      <input id={`ns-${k}`} type="number" step={step} min={0} value={Number(p[k] ?? 0)}
        onChange={(e) => set({ ...p, [k]: Number(e.target.value) })} /></div>);
  const sel_ = (p: Params, set: (x: Params) => void, k: string, label: string, opts: [string, string][]) => (
    <div className="field" key={k}><label htmlFor={`ns-${k}`}>{label}</label>
      <select id={`ns-${k}`} value={String(p[k] ?? opts[0][0])} onChange={(e) => set({ ...p, [k]: e.target.value })}>
        {opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>);
  const status = res?.estado ?? world.data?.estado ?? cfg.data?.estado ?? "PROTOTIPO · NO CALIBRADO";
  const bounds: [string, string][] = [["abierto", "Abiertos (el flujo sale)"], ["cerrado", "Cerrados (paredes)"]];
  const evKind = mode === "escenarios" ? scType : mode;

  const rainFields = <>
    {num(rainP, setRainP, "intensidad_mm_h", "Intensidad de lluvia (mm/h)")}
    {num(rainP, setRainP, "duracion_lluvia_min", "Duración de la lluvia (min)")}
    {num(rainP, setRainP, "duracion_total_min", `Duración simulada (min${lim ? `, máx. ${lim.min_max}` : ""})`)}
    {sel_(rainP, setRainP, "hietograma", "Hietograma", [["constante", "Constante"], ["triangular", "Triangular (mismo volumen, pico central)"]])}
    {sel_(rainP, setRainP, "contorno", "Bordes del dominio", bounds)}
    {num(rainP, setRainP, "fotogramas", `Fotogramas${lim ? ` (2–${lim.frames_max})` : ""}`)}
  </>;
  const eventFields = <>
    {evKind === "aluvion" && <>
      {num(evP, setEvP, "volumen_laguna_m3", "Volumen de la laguna (m³)", 1000)}
      {sel_(evP, setEvP, "reologia", "Reología", [["detritos", "Barro y detritos (Voellmy)"], ["agua", "Agua (Manning)"]])}
      {mode === "aluvion" && evP.reologia === "agua" && <label className="small"><input type="checkbox" checked={evP.erosion === true}
        onChange={(e) => setEvP({ ...evP, erosion: e.target.checked })} /> Erosión y depósito del lecho</label>}
    </>}
    {evKind === "huayco" && <>
      {num(evP, setEvP, "lluvia_mm_h", "Lluvia previa (mm/h)")}
      {num(evP, setEvP, "lluvia_h", "Duración de la lluvia previa (h)", "any")}
      <label className="small"><input type="checkbox" checked={evP.saturacion !== null}
        onChange={(e) => setEvP({ ...evP, saturacion: e.target.checked ? 1 : null })} /> Fijar la saturación del suelo (en vez de calcularla de la lluvia)</label>
      {evP.saturacion !== null && num(evP, setEvP, "saturacion", "Saturación (0–1)", 0.05)}
    </>}
    {(evKind === "huayco" || evP.reologia === "detritos") && <>
      {num(evP, setEvP, "mu", "Voellmy μ (fricción, 0–0,6)", 0.01)}
      {num(evP, setEvP, "xi", "Voellmy ξ (turbulencia, m/s²)", 50)}
    </>}
    {num(evP, setEvP, "duracion_min", `Duración del evento (min${lim ? `, máx. ${lim.min_max}` : ""})`, "any")}
    {sel_(evP, setEvP, "contorno", "Bordes del dominio", bounds)}
    {num(evP, setEvP, "fotogramas", `Fotogramas${lim ? ` (2–${lim.frames_max})` : ""}`)}
  </>;

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div><p className="eyebrow">NEUROSIM · Territorial simulation engine</p><h1>Mundo territorial</h1></div>
        <span className="badge badge-mid">{status}</span>
      </div>
      <Notice kind="dev">Terreno y caserío SINTÉTICOS generados por semilla (no son un lugar real). Agua, barro y deslizamientos se calculan en el
        servidor con modelos físicos declarados y parámetros de literatura no calibrados. Los bloques son solo apariencia: todo resultado es
        «simulado», no una predicción, una alerta, un estudio geotécnico ni una evaluación estructural.</Notice>

      <div className="row" role="tablist" aria-label="Tipo de simulación">
        {(Object.keys(MODE_LABEL) as Mode[]).map((m) => (
          <button key={m} role="tab" aria-selected={mode === m} className={mode === m ? "btn" : "btn btn-ghost"} onClick={() => setMode(m)}>{MODE_LABEL[m]}</button>))}
      </div>

      <div className="scen-grid">
        <div className="card stack scen-panel">
          <div className="field"><label htmlFor="ns-n">Tamaño del dominio (celdas por lado)</label>
            <select id="ns-n" value={n} onChange={(e) => setN(Number(e.target.value))}>
              {SIZES.filter((v) => !lim || v <= lim.n_max).map((v) => <option key={v} value={v}>{v} × {v}</option>)}</select></div>
          <div className="field"><label htmlFor="ns-seed">Semilla del terreno</label>
            <input id="ns-seed" type="number" min={0} max={10000} value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></div>

          <button className="btn btn-ghost" onClick={loadFromAssistant}
            title="Muestra en 3D la última simulación A/B/C que ejecutó el asistente en esta sesión del servidor">Cargar la simulación del asistente</button>
          {mode === "escenarios" && <>
            {sel_(scP, (x) => { setScP(x); setScen(null); }, "tipo", "Evento", [["aluvion", "Aluvión"], ["huayco", "Huayco"], ["lluvia", "Lluvia intensa"]])}
            {num(scP, setScP, "viviendas", "Viviendas del caserío (1–60)")}
            {num(scP, setScP, "retraso_min", "A · retraso de reacción sin alerta (min)", "any")}
            {num(scP, setScP, "alerta_min", "B y C · inicio de la evacuación con alerta (min)", "any")}
            {scType === "aluvion" && num(scP, setScP, "desague_c", "C · desagüe preventivo de la laguna (0–0,9)", 0.05)}
            {scType !== "aluvion" && num(scP, setScP, "reforestacion_c", "C · reforestación de laderas (0–1)", 0.05)}
            {scType === "huayco" && num(scP, setScP, "drenaje_c", "C · drenaje: saturación evitada (0–0,9)", 0.05)}
            <p className="small muted" style={{ margin: 0 }}><strong>Evento</strong></p>
          </>}
          {(mode === "lluvia" || (mode === "escenarios" && scType === "lluvia")) && rainFields}
          {(mode === "aluvion" || mode === "huayco" || (mode === "escenarios" && scType !== "lluvia")) && eventFields}

          <button className="btn" onClick={run} disabled={busy || !canRun || !world.data}>{busy ? "Calculando…" : mode === "escenarios" ? "Simular A, B y C" : "Simular"}</button>
          {!canRun && <p className="small muted">Simular requiere el rol analista (trabajo pesado). Puede explorar el terreno.</p>}
          {cfg.data && <p className="small muted" style={{ marginBottom: 0 }}>Perfil del equipo: <strong>{cfg.data.perfil}</strong>.
            Un cálculo a la vez; si el equipo no tiene memoria suficiente, el servidor no lo inicia.</p>}
          <ErrorText error={error ?? world.error ?? cfg.error} />
        </div>

        <div className="card scen-view">
          {scen && <div className="row" style={{ paddingBottom: 8 }} role="tablist" aria-label="Escenario">
            {(["A", "B", "C"] as Key[]).map((k) => (
              <button key={k} role="tab" aria-selected={sel === k} className={sel === k ? "btn" : "btn btn-ghost"} onClick={() => setSel(k)}>{scen.escenarios[k].nombre}</button>))}
            <label className="small" style={{ marginLeft: "auto" }}><input type="checkbox" checked={showSafe} onChange={(e) => setShowSafe(e.target.checked)} /> zonas seguras</label>
          </div>}
          <div className="scen-stage">
            {world.data ? <Suspense fallback={<Loading what="visor 3D" />}>
              <NeurosimScene3D world={world.data} water={water} waterExag={exag} perf={perf} fluid={fluid} terrainDelta={delta} overlay={overlay}
                houses={houseMarks} routes={routeMarks} />
            </Suspense> : <Loading what="terreno" />}
            <div className="map-overlay map-legend" style={{ maxWidth: 250 }}>
              <div className="small"><strong>{status}</strong></div>
              <div className="small muted">Procedencia: {res?.procedencia ?? world.data?.procedencia ?? "simulado"} · {world.data?.origen ?? ""}</div>
              {view === "estabilidad" && overlay ? <>
                {FS_CLASSES.map((c) => <div key={c.label}><span className="legend-dot" style={{ background: c.color }} />{c.label}</div>)}
                <div className="small muted">Sin color de FS: sin suelo (roca, cauce) o terreno llano.</div>
              </> : (world.data?.materiales ?? []).filter((m) => m.key !== "construccion").map((m) => (
                <div key={m.key}><span className="legend-dot" style={{ background: MATERIAL_COLORS[m.key] ?? UNKNOWN_COLOR }} />{m.nombre}</div>))}
              {res && view !== "estabilidad" && fluidClasses(fluid).map((c) => (
                <div key={c.label}><span className="legend-dot" style={{ background: c.color }} />{fluid === "agua" ? "Agua" : "Detritos"} {c.label}</div>))}
              {scen && <>
                {(cfg.data?.escenarios.niveles_dano ?? []).map((l, i) => <div key={l}><span className="legend-dot" style={{ background: DAMAGE_COLORS[i] }} />Vivienda: {l}</div>)}
                <div><span className="legend-dot" style={{ background: ROUTE_COLORS.ok }} />Ruta que llega a tiempo</div>
                <div><span className="legend-dot" style={{ background: ROUTE_COLORS.no }} />Ruta que no llega</div>
                {showSafe && <div><span className="legend-dot" style={{ background: SAFE_COLOR }} />Zona segura (en este escenario)</div>}
                <div className="small muted">Daño potencial ILUSTRATIVO; no es una evaluación estructural.</div>
              </>}
              {res && view !== "estabilidad" && <div className="small muted">Espesor del flujo exagerado ×{exag} (solo visual).</div>}
              {delta && <div className="small muted">Relieve con {res?.estabilidad ? "la cicatriz de los deslizamientos" : "la erosión y el depósito"} calculados.</div>}
              {world.data && lodStride(world.data.n, perf) > 1 && <div className="small muted">Vista simplificada en bloques de 2×2 celdas.</div>}
            </div>
          </div>
          <div className="scen-controls">
            <button className="btn btn-icon" onClick={() => { if (frame >= 1) setFrame(0); setView("evolucion"); setPlaying((p) => !p); }}
              disabled={!res} aria-label={playing ? "Pausar" : "Reproducir"}>{playing ? "❚❚" : "▶"}</button>
            <button className="btn btn-ghost btn-icon" onClick={() => { setPlaying(false); setFrame(0); }} disabled={!res} aria-label="Reiniciar">↺</button>
            <input type="range" min={0} max={1000} value={Math.round(frame * 1000)} disabled={!res || view !== "evolucion"} style={{ flex: 1 }}
              onChange={(e) => { setPlaying(false); setFrame(Number(e.target.value) / 1000); }} aria-label="Línea de tiempo" />
            <span className="small" style={{ minWidth: 64, textAlign: "right" }}>{res ? (view === "evolucion" ? `${fmt(tMin, 1)} min` : view) : ""}</span>
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Velocidad">
              {[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v}×</option>)}</select>
          </div>
          <div className="row small" style={{ padding: "8px 4px 0" }}>
            <label><input type="radio" checked={view === "evolucion"} onChange={() => setView("evolucion")} disabled={!res} /> Evolución</label>
            <label><input type="radio" checked={view === "maximo"} onChange={() => { setPlaying(false); setView("maximo"); }} disabled={!res} /> Profundidad máxima</label>
            {res?.estabilidad && <label><input type="radio" checked={view === "estabilidad"} onChange={() => { setPlaying(false); setView("estabilidad"); }} /> Factor de seguridad</label>}
            <label style={{ marginLeft: "auto" }}>Exageración visual del flujo{" "}
              <select value={exag} onChange={(e) => setExag(Number(e.target.value))} aria-label="Exageración visual del flujo">
                {[1, 5, 10, 20].map((v) => <option key={v} value={v}>×{v}</option>)}</select></label>
          </div>
        </div>
      </div>

      {scen && cur && <ScenarioReport scen={scen} sel={sel} />}

      {res && (
        <div className="grid grid-2">
          <div className="card">
            <h2>Resultado calculado{scen ? ` · simulación ${cur?.simulacion === "medidas" ? "con medidas (C)" : "base (A y B)"}` : ""}</h2>
            <KV data={res.resumen} />
            {res.laguna && <><h3 className="small" style={{ marginTop: 10 }}>Laguna</h3>
              <KV data={{ volumen_m3_laguna: res.laguna.volumen_m3, profundidad_max_m: res.laguna.profundidad_max_m, celdas: res.laguna.celdas }} /></>}
            {res.estabilidad && <><h3 className="small" style={{ marginTop: 10 }}>Estabilidad de laderas</h3><KV data={res.estabilidad} />
              <p className="small muted">{String(res.estabilidad.metodo)}. No es un estudio geotécnico.</p></>}
            {res.erosion && <><h3 className="small" style={{ marginTop: 10 }}>Erosión y depósito</h3><KV data={res.erosion} />
              <p className="small muted">{String(res.erosion.metodo)}.</p></>}
            <p className="small"><strong>Balance de masa:</strong> error relativo {Number(res.balance_masa.error_relativo).toExponential(1)}</p>
            <p className="small muted">{res.maximos.nota} Cálculo: {fmt(res.calculo.pasos)} pasos, {fmt(res.calculo.tiempo_s, 1)} s.</p>
            <p className="small" style={{ marginBottom: 0 }}><strong>Modelo:</strong> {res.modelo}</p>
          </div>
          <div className="card">
            <h2>Limitaciones</h2>
            <ul className="small" style={{ paddingLeft: 18, margin: 0 }}>{res.limitaciones.map((t, i) => <li key={i}>{t}</li>)}</ul>
          </div>
          <div className="card" style={{ gridColumn: "1 / -1" }}>
            <h2>Serie temporal (valores calculados en cada fotograma)</h2>
            <div className="table-wrap" style={{ maxHeight: 260, overflowY: "auto" }}><table>
              <thead><tr>{Object.keys(res.serie[0] ?? {}).map((k) => <th key={k}>{LABEL[k] ?? k}</th>)}</tr></thead>
              <tbody>{res.serie.map((r) => (
                <tr key={r.t_min}>{Object.entries(r).map(([k, v]) => <td key={k}>{fmt(v, k === "t_min" || k.endsWith("_m") || k.endsWith("_s") ? 2 : 0)}</td>)}</tr>))}</tbody>
            </table></div>
          </div>
        </div>
      )}
    </div>
  );
}

/** Comparación A/B/C y detalle por vivienda del escenario seleccionado. */
function ScenarioReport({ scen, sel }: { scen: ScenResult; sel: Key }) {
  const keys: Key[] = ["A", "B", "C"];
  const levels = Object.keys(scen.escenarios.A.resumen.viviendas_por_dano);
  const cur = scen.escenarios[sel];
  const routes = new Map(cur.rutas.map((r) => [r.id, r]));
  const tname = new Map(scen.tipologias.map((t) => [t.key, t.nombre]));
  const pp = (s: ScenSummary, g: string) => `${s.personas[g].a_salvo} / ${s.personas[g].total}`;
  return (
    <div className="grid grid-2">
      <div className="card" style={{ gridColumn: "1 / -1" }}>
        <h2>Comparación de escenarios (mismo terreno, caserío y evento)</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>Indicador</th>{keys.map((k) => <th key={k}>{scen.escenarios[k].nombre}</th>)}</tr></thead>
          <tbody>
            <tr><td>Descripción</td>{keys.map((k) => <td key={k} className="small">{scen.escenarios[k].descripcion}</td>)}</tr>
            {levels.map((l) => <tr key={l}><td>Viviendas: {l}</td>{keys.map((k) => <td key={k}>{scen.escenarios[k].resumen.viviendas_por_dano[l]}</td>)}</tr>)}
            <tr><td>Hogares que llegan a zona segura</td>{keys.map((k) => <td key={k}>{scen.escenarios[k].resumen.hogares_que_llegan}</td>)}</tr>
            <tr><td>Hogares sin ruta a tiempo</td>{keys.map((k) => <td key={k}>{scen.escenarios[k].resumen.hogares_sin_ruta_a_tiempo}</td>)}</tr>
            <tr><td>Hogares atrapados al iniciar</td>{keys.map((k) => <td key={k}>{scen.escenarios[k].resumen.hogares_atrapados}</td>)}</tr>
            <tr><td><strong>Niños a salvo</strong></td>{keys.map((k) => <td key={k}><strong>{pp(scen.escenarios[k].resumen, "ninos")}</strong></td>)}</tr>
            <tr><td>Adultos a salvo</td>{keys.map((k) => <td key={k}>{pp(scen.escenarios[k].resumen, "adultos")}</td>)}</tr>
            <tr><td>Tiempo de evacuación (mediana / máx., min)</td>{keys.map((k) => { const s = scen.escenarios[k].resumen; return (
              <td key={k}>{s.tiempo_evacuacion_mediana_min ?? "—"} / {s.tiempo_evacuacion_max_min ?? "—"}</td>); })}</tr>
          </tbody>
        </table></div>
        <p className="small muted">{scen.nota}</p>
        <p className="small muted" style={{ marginBottom: 0 }}><strong>Viviendas:</strong> {scen.aviso_viviendas} <strong>Evacuación:</strong> umbrales de
          estabilidad de personas y velocidad al caminar de {scen.fuentes_evacuacion}; los hogares con niños usan los umbrales y la velocidad de los niños.</p>
      </div>
      <div className="card" style={{ gridColumn: "1 / -1" }}>
        <h2>Viviendas · {cur.nombre}</h2>
        <div className="table-wrap" style={{ maxHeight: 320, overflowY: "auto" }}><table>
          <thead><tr><th>#</th><th>Tipología</th><th>Personas (adultos / niños)</th><th>h máx. (m)</th><th>h·v máx. (m²/s)</th>
            <th>Presión (kPa)</th><th>Horas con agua &gt; 30 cm</th><th>Daño potencial (ilustrativo)</th><th>Evacuación</th><th>Tiempo (min)</th></tr></thead>
          <tbody>{cur.viviendas.map((h) => { const r = routes.get(h.id); return (
            <tr key={h.id}><td>{h.id}</td><td>{tname.get(h.tipo) ?? h.tipo}</td><td>{h.adultos} / {h.ninos}</td><td>{fmt(h.h_max_m, 2)}</td>
              <td>{fmt(h.hv_max_m2_s, 2)}</td><td>{fmt(h.presion_kpa, 1)}</td><td>{fmt(h.horas_con_agua_30cm, 2)}</td>
              <td><span className="legend-dot" style={{ background: DAMAGE_COLORS[h.nivel] }} />{h.dano_potencial}</td>
              <td>{r ? ROUTE_STATE[r.estado] ?? r.estado : "—"}</td><td>{r?.tiempo_min ?? "—"}</td></tr>); })}</tbody>
        </table></div>
      </div>
    </div>
  );
}

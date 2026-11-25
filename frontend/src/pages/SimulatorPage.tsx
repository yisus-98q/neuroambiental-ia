import { Fragment, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState } from "../components/EmptyState";
import { Loading, Notice } from "../components/Notice";
import type { BarrierLine, CellMetric, ObstacleFeature, PickedPoint, ReachCell, SimMode, SimTrajectory } from "../maps/SimScene3D";
import { legendTicks, lightLimits, niceInterval, SEQ_STOPS, type GridMesh } from "../maps/simGeometry";
import { HYPSO_STOPS } from "../maps/terrainPalette";
import { activeContext } from "../services/activeContext";
import { api, apiBlobUrl, canWrite, fmtDate, post, session } from "../services/api";
import { useApi } from "../services/useApi";

const SimScene3D = lazy(() => import("../maps/SimScene3D"));

/* NEURO 3D SIMULATOR (misión 2.2): escena híbrida, terreno físico, obstáculos con procedencia, motor ROCKFALL de masa
   concentrada, trayectorias múltiples, comparación A–D, informes y NEUROVOICE con la ejecución activa.
   Ningún valor físico se calcula en el navegador: todo viene del servidor y de su archivo de resultados. */

interface TerrainLite { id: string; title: string; bbox: number[]; extra: { grid?: { res: number; width: number; height: number } } }
interface MeshResp extends GridMesh { id: string; valid_pct?: number; attribution?: string }
interface Param { valor: number | string | number[]; unidad: string; fuente: string; tipo_fuente: string; rango?: number[] }
interface Preset {
  parametros: Record<string, Param>; numericos: Record<string, Param>; advertencia: string; referencias: string[];
  descripciones: Record<string, string>; rangos_fisicos: Record<string, number[]>; motor: string;
}
interface Check { clave: string; estado: string; detalle: string }
interface TerrainCheck {
  validacion: { apto: boolean; resolucion_m: number; comprobaciones: Check[] };
  propiedades: { punto: Record<string, number | null> } | null;
}
interface ObstacleRecord { id: string; title: string; kind: string }
interface Stats { min: number; p50: number; p95: number; max: number }
interface RunListItem { id: string; estado: string; inicio: string; parametros: { scenario_id: string; version: number }; estado_cientifico?: string; error?: string }
interface Exposed { id: string; tipo: string; nombre: string | null; simulado: boolean; frecuencia_paso_max: number; e_p95_kj: number }
interface Barrier { nombre: string; altura_m: number; trayectorias_que_cruzan: number; cruzan_por_debajo_de_la_altura: number; energia_en_cruce_kj: Stats | null; etiqueta: string; nota: string }
interface RunResult {
  run_id: string; fecha: string; motor: string; semilla: number;
  escenario: { barreras: BarrierLine[] };
  cientifico: { estado_cientifico: string; etiquetas: string[]; motivos: string[]; aviso: string };
  datos: { dem: { titulo: string; sha256: string; fuente: string; licencia: string; crs: string }; obstaculos: { titulo: string; licencia: string }[] };
  validacion_dem: { comprobaciones: Check[] };
  masa_kg_nominal: number; rellenados_demostracion: string[];
  analisis: { n_trayectorias: number; celdas: ReachCell[]; acumulacion: unknown[]; resolucion_celda_m: number[];
    resumen: { motivos_fin: Record<string, number>; alcance_horizontal_m: Stats; angulo_alcance_deg: Stats | null; velocidad_max_m_s: Stats; energia_max_kj: Stats; impactos: Stats; area_alcanzada_km2: number; celdas_alcanzadas: number };
    comprobaciones_fisicas: Record<string, boolean | number>; nota_frecuencia: string };
  exposicion: { elementos: Exposed[]; por_tipo: Record<string, number>; nota: string };
  barreras_hipoteticas: Barrier[]; trayectorias: SimTrajectory[]; trayectorias_total: number;
  limitaciones: string[]; incertidumbre: string[]; ventana: { res_deg: number[] };
}
interface Compare {
  A: { nombre: string }; B: { nombre: string };
  cambios: Record<string, unknown>; constantes: string[]; fisica_identica: boolean; explicacion: string[];
  metricas: Record<string, { A: Stats | number; B: Stats | number }>;
  exposicion: { A: Record<string, number>; B: Record<string, number> };
}
interface Job { nombre: string; progreso?: number; detalle?: string }

const OBSTACLE_LEGEND: [string, string][] = [["vivienda", "#e8590c"], ["edificación", "#8d5524"], ["carretera", "#343a40"],
  ["camino", "#c9a66b"], ["muro", "#9c1c1c"], ["cerco", "#6c757d"], ["elemento topográfico", "#5f3dc4"],
  ["cobertura arbórea", "#2b8a3e"], ["objeto SIMULADO", "#d6336c"], ["barrera hipotética", "#e03131"]];
const fmt = (v: number | null | undefined, d = 0) => v == null || !Number.isFinite(v) ? "—" : v.toLocaleString("es-PE", { maximumFractionDigits: d, minimumFractionDigits: d });
const st = (s: Stats | null | undefined, u: string, d = 1) => s ? `P50 ${fmt(s.p50, d)} · P95 ${fmt(s.p95, d)} · máx ${fmt(s.max, d)} ${u}` : "—";
const gradient = (stops: [number, string][]) => `linear-gradient(90deg, ${stops.map(([p, c]) => `${c} ${p * 100}%`).join(",")})`;
const EDITABLE = ["dimensiones_m", "densidad_kg_m3", "restitucion_normal", "friccion_impacto", "friccion_rodadura", "velocidad_inicial_m_s", "altura_inicial_m", "gravedad_m_s2"];
const TYPE_GROUP: Record<string, "vegetacion" | "viviendas" | "infraestructura" | "obstaculos"> = { cobertura_arborea: "vegetacion",
  vivienda: "viviendas", edificacion: "viviendas", carretera: "infraestructura", camino: "infraestructura" };
const TABS = { propiedades: "Propiedades", parametros: "Parámetros", resultados: "Resultados", procedencia: "Procedencia" } as const;

function Legend({ title, min, max, unit }: { title: string; min: number; max: number; unit: string }) {
  return (
    <div className="small" style={{ display: "grid", gap: 2 }}>
      <span>{title}</span>
      <span aria-hidden style={{ height: 10, borderRadius: 4, background: gradient(SEQ_STOPS) }} />
      <span className="row" style={{ justifyContent: "space-between" }}>{legendTicks(min, max, 4).map((t) => <span key={t}>{fmt(t, max - min < 5 ? 1 : 0)}</span>)}<span>{unit}</span></span>
    </div>
  );
}

export function SimulatorPage() {
  const writable = canWrite(session.user());
  const terrains = useApi<TerrainLite[]>("/api/neuro3d/terrains");
  const preset = useApi<Preset>("/api/simulator/parameters/preset");
  const obstacleRecs = useApi<ObstacleRecord[]>("/api/simulator/obstacles/records");
  const runs = useApi<RunListItem[]>("/api/simulator/runs");
  const light = typeof document !== "undefined" && document.documentElement.dataset.perf === "on";
  const limits = lightLimits(light);
  const meshSize = light ? 256 : 512;

  const [demId, setDemId] = useState("");
  const [mesh, setMesh] = useState<MeshResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<SimMode>("voxel");
  const [exag, setExag] = useState(1.5);
  const [showContours, setShowContours] = useState(true);
  const [picked, setPicked] = useState<PickedPoint | null>(null);
  const [check, setCheck] = useState<TerrainCheck | null>(null);
  const [tab, setTab] = useState<keyof typeof TABS>("propiedades");

  const [simMode, setSimMode] = useState<"demostracion" | "cientifico">("demostracion");
  const [params, setParams] = useState<Record<string, Param> | null>(null);
  const [nTraj, setNTraj] = useState(light ? 20 : 50);
  const [seed, setSeed] = useState(42);
  const [radius, setRadius] = useState(20);
  const [win, setWin] = useState(3000);
  useEffect(() => { if (preset.data && !params) setParams(structuredClone(preset.data.parametros)); }, [preset.data, params]);

  const [selObs, setSelObs] = useState<string[]>([]);
  const [layers, setLayers] = useState({ vegetacion: true, viviendas: true, infraestructura: true, obstaculos: true });
  const [features, setFeatures] = useState<ObstacleFeature[]>([]);
  const [obsInfo, setObsInfo] = useState("");
  const [estimate, setEstimate] = useState<{ total_mb_estimado: number; bbox: number[] } | null>(null);
  const [drawing, setDrawing] = useState(false);
  const [draft, setDraft] = useState<number[][]>([]);
  const [barriers, setBarriers] = useState<BarrierLine[]>([]);
  const [barrierH, setBarrierH] = useState(3);

  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [runId, setRunId] = useState("");
  const [result, setResult] = useState<RunResult | null>(null);
  const [colorBy, setColorBy] = useState<"velocidad" | "energia">("velocidad");
  const [cellMetric, setCellMetric] = useState<CellMetric | "">("frecuencia_paso");
  const [showVectors, setShowVectors] = useState(true);
  const [playT, setPlayT] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [cmpA, setCmpA] = useState("");
  const [cmpB, setCmpB] = useState("");
  const [cmp, setCmp] = useState<Compare | null>(null);

  const list = terrains.data ?? [];
  useEffect(() => { if (!demId && list.length) setDemId(list[0].id); }, [list, demId]);
  useEffect(() => {
    if (!demId) return;
    setLoading(true); setError(null); setPicked(null); setCheck(null);
    api<MeshResp>(`/api/neuro3d/terrains/${demId}/mesh?max_size=${meshSize}`)
      .then(setMesh).catch((e) => setError((e as Error).message)).finally(() => setLoading(false));
  }, [demId, meshSize]);

  // Obstáculos del recorte del terreno (solo visualización y exposición; sin efecto físico).
  useEffect(() => {
    if (!mesh || !selObs.length) { setFeatures([]); setObsInfo(""); return; }
    api<{ total: number; features: ObstacleFeature[]; recortado: boolean }>(
      `/api/simulator/obstacles/features?record_ids=${selObs.join(",")}&bbox=${mesh.bbox.join(",")}&limit=${light ? 1500 : 8000}`)
      .then((r) => { setFeatures(r.features); setObsInfo(`${fmt(r.total)} elementos${r.recortado ? ` (se muestran ${fmt(r.features.length)} por el modo ${light ? "ligero" : "normal"})` : ""}`); })
      .catch((e) => setError((e as Error).message));
  }, [mesh, selObs, light]);
  const shownFeatures = useMemo(() => features.filter((f) => layers[TYPE_GROUP[f.properties.tipo ?? ""] ?? "obstaculos"]), [features, layers]);

  // Ejecución activa (también es el contexto de NEUROVOICE).
  const loadRun = useCallback((id: string) => {
    setRunId(id); setPlaying(false); setPlayT(0);
    activeContext.set(id || null);
    if (!id) { setResult(null); return; }
    api<RunResult>(`/api/simulator/runs/${id}?max_trajectories=${limits.maxTrajectories}`)
      .then((r) => { setResult(r); setTab("resultados"); }).catch((e) => setError((e as Error).message));
  }, [limits.maxTrajectories]);
  useEffect(() => () => activeContext.set(null), []);

  // Reproducción animada a demanda (×2 tiempo real). No cambia la física.
  const duration = useMemo(() => Math.max(0, ...(result?.trayectorias ?? []).map((t) => t.puntos.at(-1)?.[3] ?? 0)), [result]);
  const raf = useRef(0);
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    const step = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      setPlayT((t) => { const n = t + dt * 2; if (n >= duration) { setPlaying(false); return duration; } return n; });
      raf.current = requestAnimationFrame(step);
    };
    raf.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, duration]);

  const colorRange = useMemo<[number, number]>(() => {
    const r = result?.analisis.resumen;
    if (!r) return [0, 1];
    return [0, (colorBy === "energia" ? r.energia_max_kj.max : r.velocidad_max_m_s.max) || 1];
  }, [result, colorBy]);
  const cellRange = useMemo<[number, number]>(() => {
    if (!result || !cellMetric || cellMetric === "frecuencia_paso") return [0, 1];
    return [0, Math.max(1e-6, ...result.analisis.celdas.map((c) => c[cellMetric]))];
  }, [result, cellMetric]);

  function onPick(p: PickedPoint) {
    if (drawing) { setDraft((d) => [...d, [Number(p.lon.toFixed(6)), Number(p.lat.toFixed(6))]]); return; }
    setPicked(p); setCheck(null); setTab("propiedades");
    post<TerrainCheck>("/api/simulator/terrain/check", { record_id: demId, lon: p.lon, lat: p.lat, half_size_m: win })
      .then(setCheck).catch((e) => setError((e as Error).message));
  }

  function setParam(k: string, patch: Partial<Param>) {
    setParams((ps) => {
      if (!ps) return ps;
      const old = ps[k];
      const edited = patch.valor !== undefined || patch.rango !== undefined;
      return { ...ps, [k]: { ...old, ...patch,
        fuente: edited && old.tipo_fuente !== "usuario" ? `Valor editado por el usuario (preset: ${old.fuente})` : old.fuente,
        tipo_fuente: edited ? "usuario" : old.tipo_fuente } };
    });
  }

  async function watchJob<T>(p: Promise<T>): Promise<T> {
    setBusy(true);
    const timer = window.setInterval(() => {
      api<{ trabajo_en_curso: Job | null }>("/api/system/resources").then((r) => setJob(r.trabajo_en_curso)).catch(() => {});
    }, 1000);
    try { return await p; } finally { window.clearInterval(timer); setBusy(false); setJob(null); }
  }

  function scenarioBody(name: string) {
    return { name, dem_record_id: demId, start: { lon: picked!.lon, lat: picked!.lat, radio_m: radius }, window_half_m: win,
      mode: simMode, parameters: params, numeric: preset.data?.numericos, n_trajectories: nTraj, seed,
      obstacle_record_ids: selObs, barriers };
  }

  async function runScenario() {
    if (!picked || !params) return;
    setError(null);
    try {
      const sc = await post<{ id: string }>("/api/simulator/scenarios", scenarioBody(`Caída desde ${picked.lat.toFixed(4)}, ${picked.lon.toFixed(4)}`));
      const r = await watchJob(post<{ run_id: string }>(`/api/simulator/scenarios/${sc.id}/run`));
      runs.reload(); loadRun(r.run_id);
    } catch (e) { setError((e as Error).message); runs.reload(); }
  }

  async function runAbcd() {
    if (!picked || !params || !barriers.length) return;
    setError(null);
    const recs = obstacleRecs.data ?? [];
    const veg = selObs.filter((id) => recs.find((r) => r.id === id)?.kind === "cobertura_worldcover");
    const bld = selObs.filter((id) => recs.find((r) => r.id === id)?.kind === "obstaculos_osm");
    try {
      const scs = await post<{ id: string; tipo_comparacion: string }[]>("/api/simulator/scenarios/abcd",
        { base: { ...scenarioBody("Comparación A–D"), obstacle_record_ids: [], barriers: [] }, vegetation_record_ids: veg,
          building_record_ids: bld, barriers });
      const ids: Record<string, string> = {};
      for (const sc of scs) ids[sc.tipo_comparacion] = (await watchJob(post<{ run_id: string }>(`/api/simulator/scenarios/${sc.id}/run`))).run_id;
      runs.reload(); setCmpA(ids.A); setCmpB(ids.D); loadRun(ids.D);
      setCmp(await api<Compare>(`/api/simulator/compare?a=${ids.A}&b=${ids.D}`));
    } catch (e) { setError((e as Error).message); runs.reload(); }
  }

  async function cancelJob() { try { await post("/api/system/jobs/cancel"); } catch (e) { setError((e as Error).message); } }

  async function estimateObstacles() {
    if (!mesh) return;
    setError(null); setEstimate(null);
    const [minx, miny, maxx, maxy] = mesh.bbox;
    const c = picked ?? { lon: (minx + maxx) / 2, lat: (miny + maxy) / 2 };
    const h = Math.min(0.06, (win / 111_000) * 1.2);   // recorte alrededor del punto elegido (o del centro)
    const bbox = [c.lon - h, c.lat - h, c.lon + h, c.lat + h].map((v) => Number(v.toFixed(5)));
    try { setEstimate(await post("/api/simulator/obstacles/estimate", { bbox, sources: ["osm", "worldcover"] })); }
    catch (e) { setError((e as Error).message); }
  }
  async function downloadObstacles() {
    if (!estimate) return;
    try {
      const recs = await watchJob(post<{ id: string }[]>("/api/simulator/obstacles/download",
        { bbox: estimate.bbox, sources: ["osm", "worldcover"], confirmed_mb: estimate.total_mb_estimado }));
      setEstimate(null); obstacleRecs.reload(); setSelObs((s) => [...new Set([...s, ...recs.map((r) => r.id)])]);
    } catch (e) { setError((e as Error).message); }
  }

  async function download(ext: "md" | "json") {
    if (!runId) return;
    try {
      const url = await apiBlobUrl(`/api/simulator/runs/${runId}/report?format=${ext}`);
      const a = document.createElement("a"); a.href = url; a.download = `rockfall_${runId.slice(0, 8)}.${ext}`; a.click();
    } catch (e) { setError((e as Error).message); }
  }
  async function doCompare() {
    if (!cmpA || !cmpB) return;
    try { setCmp(await api<Compare>(`/api/simulator/compare?a=${cmpA}&b=${cmpB}`)); } catch (e) { setError((e as Error).message); }
  }

  const interval = useMemo(() => (mesh ? niceInterval(mesh.min, mesh.max) : 100), [mesh]);
  const dem = list.find((t) => t.id === demId);
  const cellVisual = mesh ? mesh.extent_m[0] / mesh.width : 0;
  const cellPhysical = dem?.extra.grid && mesh ? mesh.extent_m[0] / dem.extra.grid.width : 0;
  const okRuns = (runs.data ?? []).filter((r) => r.estado === "ok");
  const pt = check?.propiedades?.punto;
  const sceneBarriers = useMemo(() => [...barriers, ...(result?.escenario.barreras ?? [])], [barriers, result]);
  const cellSize = useMemo<[number, number] | undefined>(() => result ? [result.ventana.res_deg[0], result.ventana.res_deg[1]] : undefined, [result]);

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <div className="small muted" style={{ letterSpacing: ".06em" }}>NEURO 3D SIMULATOR · NEURO ROCKFALL</div>
            <h1>Simulador territorial 3D</h1>
          </div>
          <span className="row">{result
            ? <><span className="badge badge-sim">{result.cientifico.estado_cientifico}</span>{result.cientifico.etiquetas.map((l) => <span key={l} className="badge badge-mid">{l}</span>)}</>
            : <span className="badge badge-sim">Sin simulación activa</span>}</span>
        </div>
        <Notice kind="dev"><strong>Herramienta científica, no un juego.</strong> El terreno es REAL (DEM Copernicus) y el motor es un modelo de masa concentrada
          con parámetros explícitos. Calcula consecuencias de un desprendimiento SUPUESTO: no predice cuándo ni si ocurrirá. Con un DEM de ≈30 m todo resultado
          es un ESCENARIO NO CALIBRADO. Árboles, viviendas y barreras se muestran, pero NO detienen bloques.</Notice>
        {error && <p className="error" role="alert">{error}</p>}
      </div>

      {terrains.loading && !terrains.data && <Loading what="terrenos" />}
      {terrains.data && list.length === 0 && (
        <EmptyState title="No hay terrenos descargados" icon="terrain">Descargue un DEM en NEURO 3D LAB (o con «descargar-dem» del CLI). El simulador no usa terrenos inventados.</EmptyState>
      )}

      {list.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(210px, 250px) minmax(0, 1fr) minmax(260px, 330px)", gap: 16 }} className="sim-grid">
          {/* Panel izquierdo: capas */}
          <aside className="card stack" aria-label="Capas" style={{ gap: 12 }}>
            <h2>Capas</h2>
            <div className="field"><label htmlFor="sim-dem">Terreno (DEM real)</label>
              <select id="sim-dem" value={demId} onChange={(e) => setDemId(e.target.value)}>
                {list.map((t) => <option key={t.id} value={t.id}>{t.title}</option>)}</select></div>
            <div className="field"><span className="small" style={{ fontWeight: 600 }}>Representación</span>
              <div className="row" role="radiogroup" aria-label="Representación">
                <label className="switch"><input type="radio" name="mode" checked={mode === "voxel"} onChange={() => setMode("voxel")} /> Vóxel</label>
                <label className="switch"><input type="radio" name="mode" checked={mode === "cientifico"} onChange={() => setMode("cientifico")} /> Científico</label>
              </div></div>
            <label className="switch"><input type="checkbox" checked={showContours} onChange={(e) => setShowContours(e.target.checked)} /> Curvas de nivel ({fmt(interval)} m)</label>
            <div className="field"><label htmlFor="sim-exag">Exageración vertical ×{fmt(exag, 1)}</label>
              <input id="sim-exag" type="range" min={1} max={4} step={0.5} value={exag} onChange={(e) => setExag(Number(e.target.value))} /></div>

            <h3>Geología</h3>
            <p className="small muted" style={{ margin: 0 }}>La litología de INGEMMET está en NEURODISASTER. El motor no la usa: no hay propiedades de materiales documentadas, y no se asignan coeficientes por tipo de roca sin evidencia.</p>

            <h3>Objetos del territorio</h3>
            {(obstacleRecs.data ?? []).length === 0 && <p className="small muted" style={{ margin: 0 }}>Sin capas descargadas.</p>}
            {(obstacleRecs.data ?? []).map((r) => (
              <label key={r.id} className="switch small"><input type="checkbox" checked={selObs.includes(r.id)}
                onChange={(e) => setSelObs((s) => e.target.checked ? [...s, r.id] : s.filter((x) => x !== r.id))} />
                {r.kind === "cobertura_worldcover" ? "WorldCover" : "OSM"} {r.title.replace(/^[^[]*/, "")}</label>
            ))}
            {selObs.length > 0 && (
              <div className="stack" style={{ gap: 4 }}>
                {(["vegetacion", "viviendas", "infraestructura", "obstaculos"] as const).map((k) => (
                  <label key={k} className="switch small"><input type="checkbox" checked={layers[k]} onChange={(e) => setLayers({ ...layers, [k]: e.target.checked })} />
                    {{ vegetacion: "Vegetación", viviendas: "Viviendas y edificaciones", infraestructura: "Carreteras y caminos", obstaculos: "Muros y otros" }[k]}</label>
                ))}
                <span className="small muted">{obsInfo}</span>
              </div>
            )}
            <div className="small" style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "2px 6px" }} aria-label="Leyenda de objetos">
              {OBSTACLE_LEGEND.map(([k, c]) => <Fragment key={k}><span className="legend-swatch" style={{ background: c }} /><span>{k}</span></Fragment>)}
            </div>
            {writable && (
              <div className="stack" style={{ gap: 6 }}>
                <button className="btn btn-ghost" disabled={busy || !mesh} onClick={estimateObstacles}>Estimar descarga (OSM + WorldCover)</button>
                {estimate && (
                  <Notice kind="info">Recorte [{estimate.bbox.join(", ")}]: ≈{fmt(estimate.total_mb_estimado, 2)} MB.
                    <span className="row" style={{ marginTop: 6 }}><button className="btn" disabled={busy} onClick={downloadObstacles}>Descargar {fmt(estimate.total_mb_estimado, 2)} MB</button>
                      <button className="btn btn-ghost" onClick={() => setEstimate(null)}>Cancelar</button></span></Notice>
                )}
                <span className="small muted">OSM: ODbL (© colaboradores de OpenStreetMap). WorldCover: CC BY 4.0 (© ESA WorldCover 2021).</span>
              </div>
            )}

            <h3>Barreras hipotéticas</h3>
            <p className="small muted" style={{ margin: 0 }}>Solo para el escenario D: ESCENARIO DE DISEÑO NO VALIDADO. No entran en la física.</p>
            <div className="row">
              <button className={drawing ? "btn" : "btn btn-ghost"} disabled={!writable} onClick={() => { setDrawing(!drawing); setDraft([]); }}>{drawing ? "Terminar dibujo" : "Dibujar barrera"}</button>
              <input type="number" aria-label="Altura de la barrera (m)" min={0.5} max={20} step={0.5} value={barrierH} onChange={(e) => setBarrierH(Number(e.target.value))} style={{ width: 70 }} /><span className="small">m</span>
            </div>
            {drawing && <span className="small">Haga clic en el terreno para añadir vértices ({draft.length}).{" "}
              <button className="btn btn-ghost" disabled={draft.length < 2} onClick={() => { setBarriers((b) => [...b, { nombre: `Barrera ${b.length + 1}`, coordinates: draft, altura_m: barrierH }]); setDraft([]); setDrawing(false); }}>Guardar</button></span>}
            {barriers.map((b, i) => <span key={i} className="small">{b.nombre} · {b.altura_m} m · {b.coordinates.length} vértices <button className="btn btn-ghost" onClick={() => setBarriers((bs) => bs.filter((_, j) => j !== i))}>Quitar</button></span>)}
          </aside>

          {/* Panel central: visor */}
          <section className="card" aria-label="Visor 3D">
            {loading && <Loading what="malla del terreno" />}
            {mesh && (
              <Suspense fallback={<Loading what="visor 3D" />}>
                <SimScene3D mesh={mesh} mode={mode} exaggeration={exag} showContours={showContours} contourInterval={interval}
                  maxVoxels={limits.maxVoxels} picked={picked} onPick={onPick}
                  trajectories={result?.trayectorias} colorBy={colorBy} colorRange={colorRange} playT={result ? playT : undefined}
                  showVectors={showVectors} cells={result?.analisis.celdas} cellMetric={cellMetric || null} cellRange={cellRange}
                  cellSizeDeg={cellSize} obstacles={shownFeatures} barriers={sceneBarriers} draftBarrier={draft} />
              </Suspense>
            )}
            {mesh && (
              <div className="stack" style={{ gap: 8, marginTop: 8 }}>
                <div className="row small" style={{ justifyContent: "space-between" }}>
                  <span className="row" style={{ gap: 6 }}>Altitud
                    <span aria-hidden style={{ width: 120, height: 10, borderRadius: 4, background: gradient(HYPSO_STOPS) }} />
                    {fmt(mesh.min)}–{fmt(mesh.max)} m</span>
                  <span>Extensión {fmt(mesh.extent_m[0] / 1000, 1)} × {fmt(mesh.extent_m[1] / 1000, 1)} km · celda visual ≈{fmt(cellVisual)} m</span>
                </div>
                {result && (
                  <div className="grid grid-2" style={{ gap: 10 }}>
                    <div className="stack" style={{ gap: 4 }}>
                      <div className="row small">
                        <label className="switch"><input type="radio" checked={colorBy === "velocidad"} onChange={() => setColorBy("velocidad")} /> Velocidad</label>
                        <label className="switch"><input type="radio" checked={colorBy === "energia"} onChange={() => setColorBy("energia")} /> Energía</label>
                        <label className="switch"><input type="checkbox" checked={showVectors} onChange={(e) => setShowVectors(e.target.checked)} /> Vectores (científico)</label>
                      </div>
                      <Legend title={colorBy === "energia" ? "Trayectorias: energía cinética" : "Trayectorias: velocidad"} min={colorRange[0]} max={colorRange[1]} unit={colorBy === "energia" ? "kJ" : "m/s"} />
                    </div>
                    <div className="stack" style={{ gap: 4 }}>
                      <select aria-label="Métrica de la zona alcanzada" value={cellMetric} onChange={(e) => setCellMetric(e.target.value as CellMetric | "")}>
                        <option value="frecuencia_paso">Zona alcanzada: frecuencia de paso (no es probabilidad)</option>
                        <option value="v_p95">Zona alcanzada: velocidad P95</option>
                        <option value="e_p95_kj">Zona alcanzada: energía P95</option>
                        <option value="">Ocultar zona alcanzada</option>
                      </select>
                      {cellMetric && <Legend title={`Celdas del DEM de ≈${fmt(result.analisis.resolucion_celda_m[0])} m (no más finas)`} min={cellRange[0]} max={cellRange[1]}
                        unit={cellMetric === "frecuencia_paso" ? "fracción" : cellMetric === "v_p95" ? "m/s" : "kJ"} />}
                    </div>
                  </div>
                )}
              </div>
            )}
          </section>

          {/* Panel derecho: propiedades, parámetros, resultados, procedencia */}
          <aside className="card stack" aria-label="Propiedades" style={{ gap: 10 }}>
            <div className="row" role="tablist">
              {(Object.keys(TABS) as (keyof typeof TABS)[]).map((t) => (
                <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "btn" : "btn btn-ghost"} style={{ padding: "5px 10px" }} onClick={() => setTab(t)}>{TABS[t]}</button>
              ))}
            </div>

            {tab === "propiedades" && (!picked ? <p className="small muted">Haga clic sobre el terreno para elegir el punto de inicio de la caída.</p> : (
              <div className="stack" style={{ gap: 8 }}>
                <table><tbody>
                  <tr><th>Longitud</th><td>{fmt(picked.lon, 5)}</td></tr>
                  <tr><th>Latitud</th><td>{fmt(picked.lat, 5)}</td></tr>
                  <tr><th>Elevación (DEM físico)</th><td>{pt ? `${fmt(pt.elevacion_m, 1)} m` : "—"}</td></tr>
                  <tr><th>Pendiente</th><td>{pt ? `${fmt(pt.pendiente_deg, 1)}°` : "—"}</td></tr>
                  <tr><th>Orientación</th><td>{pt?.orientacion_deg != null ? `${fmt(pt.orientacion_deg)}° (hacia donde desciende)` : "—"}</td></tr>
                  <tr><th>Rugosidad (TRI)</th><td>{pt ? `${fmt(pt.rugosidad_tri_m, 1)} m` : "—"}</td></tr>
                  <tr><th>Curvatura</th><td>{pt ? fmt(pt.curvatura, 2) : "—"}</td></tr>
                </tbody></table>
                {check && (
                  <div className="stack" style={{ gap: 4 }}>
                    <strong className="small">Validación del DEM · {check.validacion.apto ? "apto para simular" : "NO apto"}</strong>
                    {check.validacion.comprobaciones.map((c) => <span key={c.clave} className="small"><span className={`badge ${c.estado === "ok" ? "badge-ok" : c.estado === "advertencia" ? "badge-mid" : "badge-high"}`}>{c.estado}</span> {c.detalle}</span>)}
                  </div>
                )}
                <p className="small muted" style={{ margin: 0 }}>Malla visual ≈{fmt(cellVisual)} m; DEM físico ≈{fmt(cellPhysical)} m. El motor usa el DEM físico, no la malla visual.</p>
              </div>
            ))}

            {tab === "parametros" && params && preset.data && (
              <div className="stack" style={{ gap: 8 }}>
                <div className="row" role="radiogroup" aria-label="Modo de simulación">
                  <label className="switch"><input type="radio" checked={simMode === "demostracion"} onChange={() => setSimMode("demostracion")} /> Demostración</label>
                  <label className="switch"><input type="radio" checked={simMode === "cientifico"} onChange={() => setSimMode("cientifico")} /> Científico</label>
                </div>
                <Notice kind="dev">{preset.data.advertencia}</Notice>
                {EDITABLE.map((k) => {
                  const p = params[k];
                  const val = Array.isArray(p.valor) ? p.valor[0] : p.valor;
                  return (
                    <div key={k} className="field">
                      <label htmlFor={`p-${k}`}>{preset.data!.descripciones[k] ?? "Diámetro del bloque"} ({p.unidad})</label>
                      <div className="row">
                        <input id={`p-${k}`} type="number" step="any" value={val as number} style={{ width: 90 }}
                          onChange={(e) => setParam(k, { valor: k === "dimensiones_m" ? [Number(e.target.value)] : Number(e.target.value) })} />
                        {p.rango && <span className="small row" style={{ gap: 4 }}>rango
                          <input aria-label={`${k} mínimo`} type="number" step="any" value={p.rango[0]} style={{ width: 70 }} onChange={(e) => setParam(k, { rango: [Number(e.target.value), p.rango![1]] })} />–
                          <input aria-label={`${k} máximo`} type="number" step="any" value={p.rango[1]} style={{ width: 70 }} onChange={(e) => setParam(k, { rango: [p.rango![0], Number(e.target.value)] })} /></span>}
                      </div>
                      <span className="small muted">{p.fuente} · <em>{p.tipo_fuente}</em></span>
                    </div>
                  );
                })}
                <div className="grid grid-2" style={{ gap: 8 }}>
                  <div className="field"><label htmlFor="p-n">Trayectorias</label><input id="p-n" type="number" min={1} max={light ? 200 : 1000} value={nTraj} onChange={(e) => setNTraj(Number(e.target.value))} /></div>
                  <div className="field"><label htmlFor="p-seed">Semilla</label><input id="p-seed" type="number" min={0} value={seed} onChange={(e) => setSeed(Number(e.target.value))} /></div>
                  <div className="field"><label htmlFor="p-r">Radio de inicio (m)</label><input id="p-r" type="number" min={0} max={500} value={radius} onChange={(e) => setRadius(Number(e.target.value))} /></div>
                  <div className="field"><label htmlFor="p-w">Ventana (m)</label><input id="p-w" type="number" min={300} max={8000} step={100} value={win} onChange={(e) => setWin(Number(e.target.value))} /></div>
                </div>
                <span className="small muted">Paso {String(preset.data.numericos.paso_tiempo_s.valor)} s · tiempo máximo {String(preset.data.numericos.tiempo_maximo_s.valor)} s · {preset.data.motor}. Referencias: {preset.data.referencias.join(" · ")}</span>
                <button className="btn btn-ghost" onClick={() => setParams(structuredClone(preset.data!.parametros))}>Restablecer preset</button>
              </div>
            )}

            {tab === "resultados" && (!result ? <p className="small muted">Elija un punto y pulse «Ejecutar», o abra una simulación guardada.</p> : (
              <div className="stack" style={{ gap: 8 }}>
                <span className="small">{result.cientifico.aviso}</span>
                <table><tbody>
                  <tr><th>Trayectorias</th><td>{result.analisis.n_trayectorias} (dibujadas {result.trayectorias.length}) · semilla {result.semilla}</td></tr>
                  <tr><th>Masa nominal</th><td>{fmt(result.masa_kg_nominal)} kg</td></tr>
                  <tr><th>Alcance</th><td>{st(result.analisis.resumen.alcance_horizontal_m, "m", 0)}</td></tr>
                  <tr><th>Ángulo de alcance</th><td>{st(result.analisis.resumen.angulo_alcance_deg, "°")}</td></tr>
                  <tr><th>Velocidad máx.</th><td>{st(result.analisis.resumen.velocidad_max_m_s, "m/s")}</td></tr>
                  <tr><th>Energía máx.</th><td>{st(result.analisis.resumen.energia_max_kj, "kJ", 0)}</td></tr>
                  <tr><th>Impactos</th><td>{st(result.analisis.resumen.impactos, "", 0)}</td></tr>
                  <tr><th>Fin</th><td>{Object.entries(result.analisis.resumen.motivos_fin).map(([k, v]) => `${k}: ${v}`).join(" · ")}</td></tr>
                  <tr><th>Zona alcanzada</th><td>{fmt(result.analisis.resumen.celdas_alcanzadas)} celdas · {fmt(result.analisis.resumen.area_alcanzada_km2, 3)} km² · {result.analisis.acumulacion.length} de acumulación</td></tr>
                </tbody></table>
                <span className="small muted">{result.analisis.nota_frecuencia}</span>
                <strong className="small">Comprobaciones físicas</strong>
                <span className="small">{Object.entries(result.analisis.comprobaciones_fisicas).map(([k, v]) => `${k}: ${String(v)}`).join(" · ")}</span>
                <strong className="small">Exposición ({Object.entries(result.exposicion.por_tipo).map(([k, v]) => `${k} ${v}`).join(", ") || "ningún elemento"})</strong>
                <span className="small muted">{result.exposicion.nota}</span>
                {result.exposicion.elementos.filter((x) => x.tipo !== "cobertura_arborea").slice(0, 12).map((x) => (
                  <span key={x.id} className="small">{x.tipo} {x.nombre ?? x.id}{x.simulado ? " (SIMULADO)" : ""} · frecuencia {fmt(x.frecuencia_paso_max, 2)} · E P95 {fmt(x.e_p95_kj)} kJ</span>))}
                {result.barreras_hipoteticas.map((b) => (
                  <Notice key={b.nombre} kind="dev"><strong>{b.etiqueta}</strong>: {b.nombre} ({b.altura_m} m) · la cruzan {b.trayectorias_que_cruzan}, por debajo de su altura {b.cruzan_por_debajo_de_la_altura} · E en el cruce {st(b.energia_en_cruce_kj, "kJ", 0)}. {b.nota}</Notice>))}
                <strong className="small">Incertidumbre</strong>
                {result.incertidumbre.map((u) => <span key={u} className="small">{u}</span>)}
                <strong className="small">Advertencias y limitaciones</strong>
                {result.limitaciones.map((u) => <span key={u} className="small">• {u}</span>)}
                <div className="row"><button className="btn btn-ghost" onClick={() => download("md")}>Informe (.md)</button><button className="btn btn-ghost" onClick={() => download("json")}>Resultados (.json)</button></div>
              </div>
            ))}

            {tab === "procedencia" && (!result ? <p className="small muted">Sin simulación activa.</p> : (
              <div className="stack" style={{ gap: 6 }}>
                <span className="small"><strong>DEM:</strong> {result.datos.dem.titulo} · {result.datos.dem.fuente} · {result.datos.dem.licencia} · CRS {result.datos.dem.crs} · SHA-256 {result.datos.dem.sha256?.slice(0, 16)}…</span>
                {result.datos.obstaculos.map((o) => <span key={o.titulo} className="small"><strong>Objetos:</strong> {o.titulo} · {o.licencia}</span>)}
                <span className="small"><strong>Motor:</strong> {result.motor} · semilla {result.semilla} · {fmtDate(result.fecha)}</span>
                {result.rellenados_demostracion.length > 0 && <span className="small"><strong>Rellenados para la demostración:</strong> {result.rellenados_demostracion.join(", ")}</span>}
                <strong className="small">Estado científico: {result.cientifico.estado_cientifico}</strong>
                {result.cientifico.motivos.map((m) => <span key={m} className="small">• {m}</span>)}
                <strong className="small">Validación del DEM</strong>
                {result.validacion_dem.comprobaciones.map((c) => <span key={c.clave} className="small">[{c.estado}] {c.detalle}</span>)}
              </div>
            ))}
          </aside>
        </div>
      )}

      {list.length > 0 && (
        <div className="grid grid-2">
          <div className="card stack" style={{ gap: 8 }}>
            <h2>Simulaciones registradas</h2>
            {(runs.data ?? []).length === 0 ? <p className="small muted">Aún no hay simulaciones.</p> : (
              <div className="table-wrap"><table><thead><tr><th>Fecha</th><th>Estado</th><th>Estado científico</th><th /></tr></thead><tbody>
                {(runs.data ?? []).slice(0, 15).map((r) => (
                  <tr key={r.id}><td className="small">{fmtDate(r.inicio)}<br />v{r.parametros?.version} · {r.id.slice(0, 8)}</td>
                    <td className="small">{r.estado}{r.error ? `: ${r.error}` : ""}</td><td className="small">{r.estado_cientifico ?? "—"}</td>
                    <td>{r.estado === "ok" && <button className="btn btn-ghost" onClick={() => loadRun(r.id)} aria-pressed={r.id === runId}>{r.id === runId ? "Activa" : "Abrir"}</button>}</td></tr>))}
              </tbody></table></div>
            )}
          </div>
          <div className="card stack" style={{ gap: 8 }}>
            <h2>Comparar escenarios</h2>
            <div className="row">
              <select aria-label="Escenario A" value={cmpA} onChange={(e) => setCmpA(e.target.value)}><option value="">A…</option>{okRuns.map((r) => <option key={r.id} value={r.id}>{r.id.slice(0, 8)} · v{r.parametros?.version}</option>)}</select>
              <select aria-label="Escenario B" value={cmpB} onChange={(e) => setCmpB(e.target.value)}><option value="">B…</option>{okRuns.map((r) => <option key={r.id} value={r.id}>{r.id.slice(0, 8)} · v{r.parametros?.version}</option>)}</select>
              <button className="btn btn-ghost" disabled={!cmpA || !cmpB} onClick={doCompare}>Comparar</button>
            </div>
            <button className="btn btn-ghost" disabled={!writable || busy || !picked || !barriers.length} onClick={runAbcd}>Crear y ejecutar A–D (requiere punto y una barrera)</button>
            <span className="small muted">A sin obstáculos · B vegetación · C construcciones y muros · D C + barreras hipotéticas. Mismo punto, parámetros y semilla.</span>
            {cmp && (
              <div className="stack" style={{ gap: 6 }}>
                <span className="small"><strong>A:</strong> {cmp.A.nombre} · <strong>B:</strong> {cmp.B.nombre}</span>
                {cmp.explicacion.map((e) => <Notice key={e} kind={cmp.fisica_identica ? "info" : "dev"}>{e}</Notice>)}
                <span className="small"><strong>Qué cambió:</strong> {Object.keys(cmp.cambios).join(", ") || "nada"}</span>
                <span className="small"><strong>Constantes:</strong> {cmp.constantes.join(", ")}</span>
                <span className="small"><strong>Exposición:</strong> A {JSON.stringify(cmp.exposicion.A)} · B {JSON.stringify(cmp.exposicion.B)}</span>
                {Object.entries(cmp.metricas).map(([k, m]) => <span key={k} className="small">{k}: {typeof m.A === "number" ? `${m.A} → ${m.B}` : `P95 ${(m.A as Stats).p95} → ${(m.B as Stats).p95}`}</span>)}
              </div>
            )}
          </div>
        </div>
      )}

      {/* Barra inferior: simulación */}
      <div className="card row" style={{ justifyContent: "space-between", position: "sticky", bottom: 8, zIndex: 5 }} aria-label="Control de simulación">
        <span className="small" style={{ minWidth: 0, flex: 1 }}>
          <strong>Estado:</strong> {busy ? `${job?.detalle ?? job?.nombre ?? "procesando"}…` : result ? `simulación ${result.run_id.slice(0, 8)} cargada` : picked ? "punto elegido: listo para ejecutar" : "elija un punto de inicio"}
          {busy && <> · <progress max={1} value={job?.progreso ?? 0} style={{ verticalAlign: "middle", width: 120 }} /> {fmt((job?.progreso ?? 0) * 100)} %</>}
          {result && <> · Tiempo de simulación: {fmt(playT, 1)} / {fmt(duration, 1)} s</>}
        </span>
        <span className="row">
          <button className="btn" disabled={!writable || busy || !picked || !params || drawing} onClick={runScenario} data-tip={!writable ? "Requiere rol analista" : undefined}>Ejecutar</button>
          <button className="btn btn-ghost" disabled={!result} onClick={() => { if (playT >= duration) setPlayT(0); setPlaying(!playing); }}>{playing ? "Pausar" : "Reproducir"}</button>
          <button className="btn btn-ghost" disabled={!result} onClick={() => { setPlaying(false); setPlayT(0); }}>Reiniciar</button>
          <button className="btn btn-ghost" disabled={!busy} onClick={cancelJob}>Cancelar</button>
        </span>
      </div>
    </div>
  );
}

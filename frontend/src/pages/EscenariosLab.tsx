import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { ErrorText, Loading, Notice } from "../components/Notice";
import type { CityData, Layers, SimData } from "../maps/ScenarioScene3D";
import { post } from "../services/api";
import { usePrefs } from "../services/prefs";
import { useApi } from "../services/useApi";

const ScenarioScene3D = lazy(() => import("../maps/ScenarioScene3D"));

interface Config { fenomenos: string[]; medidas: string[]; parametros: Record<string, Record<string, number>>; estado: string }
interface Sim extends SimData {
  estado: string; modelo: string; parametros: Record<string, number>; notas: string[]; resumen: Record<string, number>;
  criterio_exposicion: string; polvo_nota: string; casas_reubicadas: number[];
}
interface Cmp { escenarios: Record<string, { medidas: string[]; resumen: Record<string, number>; reubicadas: number }>; nota: string }

const PHEN_LABEL: Record<string, string> = { rockfall: "Caída de rocas", huayco: "Huayco / aluvión", inundacion: "Inundación", deslizamiento: "Deslizamiento", polvo: "Nube de polvo" };
const MEAS_LABEL: Record<string, string> = { muro: "Muro de protección (hipotético)", reforestacion: "Reforestación de ladera",
  reubicacion: "Reubicación de viviendas expuestas", monitoreo: "Monitoreo y alerta" };
const PARAM_LABEL: Record<string, string> = { bloques: "Bloques", masa_t: "Masa (t)", friccion: "Fricción μ", resistencia_arboles: "Resistencia árboles",
  volumen_m3: "Volumen (m³)", umbral_m: "Umbral de movilidad (m)", deposito: "Tasa de depósito", altura_m: "Subida del río (m)",
  angulo_alcance: "Ángulo de alcance H/L", viento_m_s: "Viento (m/s)", direccion_deg: "Dirección del viento (°, 90 = este)",
  difusion_m2_s: "Difusión (m²/s)", emision: "Emisión relativa" };

/** NEURO 3D LAB · escenarios: ciudad sintética de bloques con fenómenos animados y comparador de medidas. */
export function EscenariosLab() {
  const { perf } = usePrefs();
  const cfg = useApi<Config>("/api/escenarios/config");
  const [seed, setSeed] = useState(7);
  const city = useApi<CityData>(`/api/escenarios/ciudad?semilla=${seed}`);
  const [phen, setPhen] = useState("huayco");
  const [params, setParams] = useState<Record<string, number>>({});
  const [measures, setMeasures] = useState<string[]>([]);
  const [sim, setSim] = useState<Sim | null>(null);
  const [cmp, setCmp] = useState<Cmp | null>(null);
  const [frame, setFrame] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [hora, setHora] = useState(11);
  const [sombras, setSombras] = useState(false);
  const [layers, setLayers] = useState<Layers>({ arboles: true, casas: true, fenomeno: true, polvo: true, exposicion: true });
  const raf = useRef(0);

  useEffect(() => { if (cfg.data) setParams({ ...cfg.data.parametros[phen] }); }, [cfg.data, phen]);

  useEffect(() => {                         // reloj de la animación (duración base: 8 s)
    if (!playing) return;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = (now - last) / 1000; last = now;
      setFrame((f) => { const nf = f + (dt * speed) / 8; if (nf >= 1) { setPlaying(false); return 1; } return nf; });
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [playing, speed]);

  async function run() {
    setBusy(true); setError(null); setCmp(null);
    try {
      const r = await post<Sim>("/api/escenarios/simular", { fenomeno: phen, parametros: params, medidas: measures, semilla: seed });
      setSim(r); setFrame(0); setPlaying(true);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function compare() {
    setBusy(true); setError(null);
    try {
      setCmp(await post<Cmp>("/api/escenarios/comparar", { fenomeno: phen, parametros: params, semilla: seed, escenarios: {
        "A · sin medidas": [], "B · muro": ["muro"], "C · reforestación": ["reforestacion"],
        "D · monitoreo": ["monitoreo"], "E · combinado": ["muro", "reforestacion", "reubicacion", "monitoreo"] } }));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const toggleM = (k: string) => setMeasures((m) => (m.includes(k) ? m.filter((x) => x !== k) : [...m, k]));

  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div><p className="eyebrow">NEURO 3D LAB · Territorial scenario engine</p><h1>Laboratorio de escenarios</h1></div>
        <span className="badge badge-mid">{cfg.data?.estado ?? "ESCENARIO ILUSTRATIVO · NO CALIBRADO"}</span>
      </div>
      <Notice kind="dev">Ciudad y terreno SINTÉTICOS. Los fenómenos usan modelos simplificados declarados y sirven para explorar y comparar,
        no para predecir. Las medidas tienen efectos paramétricos hipotéticos: una visualización no demuestra que un escenario sea seguro.</Notice>

      <div className="scen-grid">
        <div className="card stack scen-panel">
          <div className="field"><label htmlFor="e-f">Fenómeno</label>
            <select id="e-f" value={phen} onChange={(e) => { setPhen(e.target.value); setSim(null); setCmp(null); }}>
              {(cfg.data?.fenomenos ?? []).map((f) => <option key={f} value={f}>{PHEN_LABEL[f] ?? f}</option>)}</select></div>
          {Object.entries(params).map(([k, v]) => (
            <div key={k} className="field"><label htmlFor={`e-${k}`}>{PARAM_LABEL[k] ?? k}</label>
              <input id={`e-${k}`} type="number" step="any" min={0} value={v} onChange={(e) => setParams({ ...params, [k]: Number(e.target.value) })} /></div>
          ))}
          <div className="small"><strong>Medidas</strong>
            {(cfg.data?.medidas ?? []).map((m) => (
              <label key={m} className="small" style={{ display: "block" }}><input type="checkbox" checked={measures.includes(m)} onChange={() => toggleM(m)} /> {MEAS_LABEL[m] ?? m}</label>))}</div>
          <div className="field"><label htmlFor="e-s">Semilla (ciudad y aleatoriedad)</label>
            <input id="e-s" type="number" min={0} max={10000} value={seed} onChange={(e) => { setSeed(Number(e.target.value)); setSim(null); setCmp(null); }} /></div>
          <div className="row"><button className="btn" onClick={run} disabled={busy || !city.data}>{busy ? "Calculando…" : "Simular"}</button>
            <button className="btn btn-ghost" onClick={compare} disabled={busy}>Comparar medidas A–E</button></div>
          <ErrorText error={error} />
        </div>

        <div className="card scen-view">
          <div className="scen-stage">
            {city.data ? <Suspense fallback={<Loading what="escena 3D" />}>
              <ScenarioScene3D city={city.data} sim={sim} frame={frame} layers={layers} playing={playing} perf={perf} hora={hora} sombras={sombras} />
            </Suspense> : <Loading what="ciudad sintética" />}
            {sim && <div className="map-overlay map-legend">
              <div><span className="legend-dot" style={{ background: "#f28b82" }} />Exposición alta</div>
              <div><span className="legend-dot" style={{ background: "#e9c46a" }} />Intermedia</div>
              <div><span className="legend-dot" style={{ background: "#8fe0b0" }} />Relativamente baja</div>
              <div><span className="legend-dot" style={{ background: "#eeeeea" }} />No evaluada / sin cálculo</div>
            </div>}
          </div>
          <div className="scen-controls">
            <button className="btn btn-icon" onClick={() => { if (frame >= 1) setFrame(0); setPlaying((p) => !p); }} disabled={!sim} aria-label={playing ? "Pausar" : "Reproducir"}>{playing ? "❚❚" : "▶"}</button>
            <button className="btn btn-ghost btn-icon" onClick={() => { setPlaying(false); setFrame(0); }} disabled={!sim} aria-label="Reiniciar">↺</button>
            <input type="range" min={0} max={1000} value={Math.round(frame * 1000)} onChange={(e) => { setPlaying(false); setFrame(Number(e.target.value) / 1000); }} disabled={!sim} style={{ flex: 1 }} aria-label="Línea de tiempo" />
            <select value={speed} onChange={(e) => setSpeed(Number(e.target.value))} aria-label="Velocidad">
              {[0.5, 1, 2, 4].map((v) => <option key={v} value={v}>{v}×</option>)}</select>
          </div>
          <div className="row small" style={{ padding: "8px 4px 0" }}>
            {(Object.keys(layers) as (keyof Layers)[]).map((k) => (
              <label key={k}><input type="checkbox" checked={layers[k]} onChange={() => setLayers({ ...layers, [k]: !layers[k] })} /> {k}</label>))}
            <label style={{ marginLeft: "auto" }}>Hora {String(Math.floor(hora)).padStart(2, "0")}:00{" "}
              <input type="range" min={5} max={19} step={0.5} value={hora} onChange={(e) => setHora(Number(e.target.value))} aria-label="Hora del día" style={{ width: 110, verticalAlign: "middle" }} /></label>
            <label title={perf ? "Desactivadas en modo rendimiento" : ""}><input type="checkbox" checked={sombras} disabled={perf} onChange={(e) => setSombras(e.target.checked)} /> sombras</label>
          </div>
        </div>
      </div>

      {sim && (
        <div className="grid grid-2">
          <div className="card">
            <h2>Resultado · {PHEN_LABEL[sim.fenomeno]}</h2>
            <p className="small">Viviendas: <strong>{sim.resumen.alta}</strong> exposición alta · <strong>{sim.resumen.intermedia}</strong> intermedia ·{" "}
              <strong>{sim.resumen.baja}</strong> relativamente baja{sim.casas_reubicadas.length ? ` · ${sim.casas_reubicadas.length} reubicadas` : ""}</p>
            <p className="small muted">{sim.criterio_exposicion}</p>
            <p className="small"><strong>Modelo:</strong> {sim.modelo}</p>
            <p className="small muted" style={{ marginBottom: 0 }}>{sim.polvo_nota}</p>
          </div>
          <div className="card">
            <h2>Medidas y supuestos</h2>
            {sim.notas.length === 0 ? <p className="small muted">Escenario sin medidas.</p> :
              <ul className="small" style={{ paddingLeft: 18, margin: 0 }}>{sim.notas.map((n, i) => <li key={i}>{n}</li>)}</ul>}
          </div>
        </div>
      )}
      {cmp && (
        <div className="card">
          <h2>Comparador de medidas (misma semilla y parámetros)</h2>
          <div className="table-wrap"><table>
            <thead><tr><th>Escenario</th><th>Alta</th><th>Intermedia</th><th>Relativamente baja</th><th>Reubicadas</th></tr></thead>
            <tbody>{Object.entries(cmp.escenarios).map(([k, v]) => (
              <tr key={k}><td>{k}</td><td>{v.resumen.alta}</td><td>{v.resumen.intermedia}</td><td>{v.resumen.baja}</td><td>{v.reubicadas}</td></tr>))}</tbody>
          </table></div>
          <p className="small muted" style={{ marginBottom: 0 }}>{cmp.nota}</p>
        </div>
      )}
    </div>
  );
}

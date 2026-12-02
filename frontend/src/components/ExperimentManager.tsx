import { useEffect, useState, type FormEvent } from "react";
import { fmtDate, post } from "../services/api";
import type { DataRecord } from "../services/types";
import { useApi } from "../services/useApi";
import { EmptyState } from "./EmptyState";
import { ErrorText, Loading, Notice } from "./Notice";

interface Campaign {
  id: string; nombre: string; estado: string; tarea: string; objetivo: string; variables: string[]; total: number;
  hechos: number; fallidos: number; siguiente: number; perfil: string; notas: string; creada: string; limite_perfil_actual: number;
}
interface Row { algoritmo: string; division: string; sin_variable: string | null; n: number; media: number; desv: number | null }
interface Detail extends Campaign {
  comparacion: { metrica: string; mayor_es_mejor: boolean; filas: Row[]; fallidos: Record<string, number>;
    advertencias: string[]; recomendaciones: string[]; nota: string };
  trabajo: { nombre: string; detalle?: string } | null;
}

const ALGOS: Record<string, string[]> = {
  clasificacion: ["random_forest", "regresion_logistica", "hist_gradient_boosting", "mlp"],
  regresion: ["random_forest", "ridge", "hist_gradient_boosting", "mlp"],
};
type NNField = { k: string; label: string; kind: "text" | "num" | "bool" | "sel"; opts?: string[]; ph?: string };
const CAPAS: NNField = { k: "capas", label: "Capas (neuronas, separadas por coma)", kind: "text", ph: "64, 32" };
const NN_FIELDS: Record<string, NNField[]> = {
  mlp: [CAPAS, { k: "activacion", label: "Activación", kind: "sel", opts: ["relu", "tanh", "logistic"] },
    { k: "solver", label: "Optimizador", kind: "sel", opts: ["adam", "sgd", "lbfgs"] },
    { k: "tasa_aprendizaje", label: "Tasa de aprendizaje", kind: "num", ph: "0.001" },
    { k: "alpha", label: "Regularización L2 (alpha)", kind: "num", ph: "0.0001" },
    { k: "max_iter", label: "Iteraciones máx.", kind: "num", ph: "500" }, { k: "batch", label: "Tamaño de lote", kind: "num", ph: "200" },
    { k: "paciencia", label: "Paciencia (parada temprana)", kind: "num", ph: "10" },
    { k: "early_stopping", label: "Parada temprana", kind: "bool" }],
  red_profunda: [CAPAS, { k: "activacion", label: "Activación", kind: "sel", opts: ["relu", "tanh", "gelu", "silu", "leaky_relu"] },
    { k: "optimizador", label: "Optimizador", kind: "sel", opts: ["adam", "adamw", "sgd", "rmsprop"] },
    { k: "tasa_aprendizaje", label: "Tasa de aprendizaje", kind: "num", ph: "0.001" },
    { k: "weight_decay", label: "Weight decay", kind: "num", ph: "0.0001" }, { k: "dropout", label: "Dropout (0–0,7)", kind: "num", ph: "0.1" },
    { k: "epocas", label: "Épocas máx.", kind: "num", ph: "100" }, { k: "batch", label: "Tamaño de lote", kind: "num", ph: "64" },
    { k: "paciencia", label: "Paciencia (parada temprana)", kind: "num", ph: "10" },
    { k: "batchnorm", label: "Batch normalization", kind: "bool" }],
};
/** Convierte lo escrito en el formulario a {algoritmo: {parametro: valor}}; lo vacío se omite (valores por defecto). */
function buildParams(algos: string[], pp: Record<string, Record<string, string>>) {
  const out: Record<string, Record<string, unknown>> = {};
  for (const a of algos) {
    for (const fd of NN_FIELDS[a] ?? []) {
      const raw = pp[a]?.[fd.k];
      if (raw === undefined || raw === "") continue;
      const v = fd.kind === "bool" ? raw === "true" : fd.kind === "num" ? Number(raw.replace(",", "."))
        : fd.k === "capas" ? raw.split(",").map((x) => Number(x.trim())) : raw;
      (out[a] ??= {})[fd.k] = v;
    }
  }
  return out;
}
const STATE_CLS: Record<string, string> = { completada: "badge-ok", ejecutando: "badge-partial", en_cola: "badge-partial",
  pausada: "badge-mid", cancelada: "badge-dev", borrador: "badge-dev" };

function CampaignDetail({ id, onChange }: { id: string; onChange: () => void }) {
  const d = useApi<Detail>(`/api/lab/campaigns/${id}`);
  const [error, setError] = useState<string | null>(null);
  const live = d.data && ["ejecutando", "en_cola"].includes(d.data.estado);
  useEffect(() => {                                   // progreso en vivo solo mientras corre
    if (!live) return;
    const t = setInterval(d.reload, 3000);
    return () => clearInterval(t);
  }, [live, d.reload]);

  async function act(accion: string) {
    setError(null);
    try { await post(`/api/lab/campaigns/${id}/action`, { accion }); d.reload(); onChange(); }
    catch (e) { setError((e as Error).message); }
  }
  if (!d.data) return d.error ? <ErrorText error={d.error} /> : <Loading what="campaña" />;
  const c = d.data;
  const pct = c.total ? Math.round(((c.hechos + c.fallidos) / c.total) * 100) : 0;
  const comp = c.comparacion;
  return (
    <div className="card stack">
      <div className="card-head"><h2>{c.nombre}</h2><span className={`badge ${STATE_CLS[c.estado] ?? "badge-dev"}`}>{c.estado}</span></div>
      <p className="small muted" style={{ margin: 0 }}>{c.tarea} · objetivo «{c.objetivo}» · variables: {c.variables.join(", ")} · creada {fmtDate(c.creada)}</p>
      {c.notas && <Notice kind="dev">{c.notas}</Notice>}
      <div>
        <div className="meter" style={{ height: 8 }}><span style={{ width: `${pct}%`, background: "var(--accent)" }} /></div>
        <p className="small" style={{ margin: "6px 0 0" }}>{c.hechos + c.fallidos} de {c.total} experimentos ({pct} %) · correctos {c.hechos} · fallidos {c.fallidos}
          {live && c.trabajo ? ` · ahora: ${c.trabajo.detalle ?? c.trabajo.nombre}` : ""}</p>
      </div>
      <div className="row">
        {["borrador"].includes(c.estado) && <button className="btn" onClick={() => act("iniciar")}>Iniciar ({c.total - c.siguiente})</button>}
        {live && <button className="btn btn-ghost" onClick={() => act("pausar")}>Pausar</button>}
        {c.estado === "pausada" && <button className="btn" onClick={() => act("reanudar")}>Reanudar</button>}
        {!["completada", "cancelada"].includes(c.estado) && <button className="btn btn-ghost" onClick={() => act("cancelar")}>Cancelar</button>}
        <span className="small muted">Este equipo admite hasta {c.limite_perfil_actual} experimentos por inicio; se ejecutan de uno en uno.</span>
      </div>
      <ErrorText error={error} />
      {comp.filas.length > 0 && (
        <div className="table-wrap"><table>
          <thead><tr><th>Algoritmo</th><th>División</th><th>Variable quitada</th><th>n</th><th>{comp.metrica} (media)</th><th>Desv.</th></tr></thead>
          <tbody>{comp.filas.map((r, i) => (
            <tr key={i}><td>{i === 0 ? <strong>{r.algoritmo}</strong> : r.algoritmo}</td><td>{r.division}</td><td>{r.sin_variable ?? "—"}</td>
              <td>{r.n}</td><td>{r.media}</td><td>{r.desv ?? "—"}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      {comp.advertencias.map((w, i) => <Notice key={i} kind="danger">{w}</Notice>)}
      {comp.recomendaciones.length > 0 && <div><strong className="small">Experimentos recomendados</strong>
        <ul className="small" style={{ margin: "4px 0 0", paddingLeft: 18 }}>{comp.recomendaciones.map((r, i) => <li key={i}>{r}</li>)}</ul></div>}
      {Object.keys(comp.fallidos).length > 0 && <div className="small"><strong>Errores</strong>
        <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>{Object.entries(comp.fallidos).map(([m, n]) => <li key={m}>{n}× {m}</li>)}</ul></div>}
      <p className="small muted" style={{ margin: 0 }}>{comp.nota}</p>
    </div>
  );
}

/** Experiment Manager: campañas planificadas (≤ 1.000) que se ejecutan en cola, nunca en paralelo. */
export function ExperimentManager() {
  const list = useApi<Campaign[]>("/api/lab/campaigns");
  const csvs = useApi<DataRecord[]>("/api/neurodata/records?limit=200&data_type=csv");
  const [sel, setSel] = useState<string | null>(null);
  const doms = useApi<{ clave: string; nombre: string; tarea: string; objetivo_ejemplo: string; variables_ejemplo: string[];
    divisiones: string[]; algoritmos: string[]; metrica: string; limitaciones: string }[]>("/api/lab/domains");
  const [dom, setDom] = useState("");
  const alg = useApi<{ algoritmos: Record<string, string[]>; pytorch: boolean }>("/api/lab/algorithms");
  const AL = alg.data?.algoritmos ?? ALGOS;
  const [pp, setPp] = useState<Record<string, Record<string, string>>>({});
  const setP = (a: string, k: string, v: string) => setPp({ ...pp, [a]: { ...pp[a], [k]: v } });
  const [f, setF] = useState({ nombre: "", dataset_id: "", tarea: "clasificacion", objetivo: "", variables: "",
    algoritmos: ["random_forest", "regresion_logistica"], divisiones: ["aleatorio", "espacial"], n_semillas: 3, ablacion: false });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const preview = f.algoritmos.length * f.divisiones.length * f.n_semillas *
    (f.ablacion ? 1 + f.variables.split(",").filter((v) => v.trim()).length : 1);

  async function create(e: FormEvent) {
    e.preventDefault(); setError(null); setBusy(true);
    try {
      const c = await post<Campaign>("/api/lab/campaigns", { ...f, dominio: dom || null, variables: f.variables.split(",").map((v) => v.trim()).filter(Boolean),
        parametros: buildParams(f.algoritmos, pp) });
      setSel(c.id); list.reload();
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }
  const toggle = (k: "algoritmos" | "divisiones", v: string) =>
    setF({ ...f, [k]: f[k].includes(v) ? f[k].filter((x) => x !== v) : [...f[k], v] });

  return (
    <div className="stack">
      <Notice kind="info">Una campaña planifica hasta 1.000 experimentos y los ejecuta en cola, uno a uno, con pausa y reanudación.
        Nada se ejecuta al crearla. La cantidad de experimentos no es evidencia de calidad: lo es la validación.</Notice>
      <div className="grid grid-2">
        <form className="card stack" onSubmit={create}>
          <h2>Nueva campaña</h2>
          <div className="field"><label htmlFor="c-dm">Dominio (plantilla del Training Core)</label>
            <select id="c-dm" value={dom} onChange={(e) => {
              const d = doms.data?.find((x) => x.clave === e.target.value); setDom(e.target.value);
              if (d) setF({ ...f, tarea: d.tarea, objetivo: f.objetivo || d.objetivo_ejemplo, variables: f.variables || d.variables_ejemplo.join(", "),
                algoritmos: d.algoritmos, divisiones: d.divisiones });
            }}><option value="">Sin plantilla</option>{doms.data?.map((d) => <option key={d.clave} value={d.clave}>{d.nombre}</option>)}</select></div>
          {dom && doms.data && (() => { const d = doms.data.find((x) => x.clave === dom)!; return (
            <p className="small muted" style={{ margin: 0 }}>Métrica principal: {d.metrica}. {d.limitaciones}</p>); })()}
          <div className="field"><label htmlFor="c-n">Nombre</label><input id="c-n" required maxLength={160} value={f.nombre} onChange={(e) => setF({ ...f, nombre: e.target.value })} /></div>
          <div className="field"><label htmlFor="c-d">Dataset (CSV válido)</label>
            <select id="c-d" required value={f.dataset_id} onChange={(e) => setF({ ...f, dataset_id: e.target.value })}>
              <option value="">Seleccione…</option>
              {csvs.data?.filter((r) => r.validation_status === "valido").map((r) => <option key={r.id} value={r.id}>{r.title || r.id.slice(0, 8)}{r.is_simulated ? " (SIMULADO)" : ""}</option>)}
            </select></div>
          <div className="grid grid-2">
            <div className="field"><label htmlFor="c-t">Tarea</label><select id="c-t" value={f.tarea} onChange={(e) => setF({ ...f, tarea: e.target.value, algoritmos: [AL[e.target.value][0]] })}>
              <option value="clasificacion">Clasificación</option><option value="regresion">Regresión</option></select></div>
            <div className="field"><label htmlFor="c-o">Columna objetivo</label><input id="c-o" required value={f.objetivo} onChange={(e) => setF({ ...f, objetivo: e.target.value })} /></div>
          </div>
          <div className="field"><label htmlFor="c-v">Variables (separadas por coma)</label><input id="c-v" required value={f.variables} onChange={(e) => setF({ ...f, variables: e.target.value })} placeholder="pendiente, ndvi, precipitacion" /></div>
          <div className="small"><strong>Algoritmos</strong><div className="row">{AL[f.tarea].map((a) => (
            <label key={a} className="small"><input type="checkbox" checked={f.algoritmos.includes(a)} onChange={() => toggle("algoritmos", a)} /> {a}</label>))}</div>
            {alg.data && !alg.data.pytorch && <p className="small muted" style={{ margin: 0 }}>«red_profunda» no está disponible: PyTorch no está instalado en este equipo.</p>}</div>
          {f.algoritmos.filter((a) => NN_FIELDS[a]).map((a) => (
            <details key={a} className="card" open><summary><strong>Parámetros de {a}</strong> <span className="small muted">(vacío = valor por defecto)</span></summary>
              <div className="grid grid-2">{NN_FIELDS[a].map((fd) => (
                <div className="field" key={fd.k}><label htmlFor={`p-${a}-${fd.k}`}>{fd.label}</label>
                  {fd.kind === "sel" ? (
                    <select id={`p-${a}-${fd.k}`} value={pp[a]?.[fd.k] ?? ""} onChange={(e) => setP(a, fd.k, e.target.value)}>
                      <option value="">Por defecto</option>{fd.opts!.map((o) => <option key={o} value={o}>{o}</option>)}</select>
                  ) : fd.kind === "bool" ? (
                    <select id={`p-${a}-${fd.k}`} value={pp[a]?.[fd.k] ?? ""} onChange={(e) => setP(a, fd.k, e.target.value)}>
                      <option value="">Por defecto</option><option value="true">Sí</option><option value="false">No</option></select>
                  ) : (
                    <input id={`p-${a}-${fd.k}`} placeholder={fd.ph} value={pp[a]?.[fd.k] ?? ""} onChange={(e) => setP(a, fd.k, e.target.value)} />
                  )}</div>))}</div></details>))}
          <div className="small"><strong>Divisiones</strong><div className="row">{["aleatorio", "espacial"].map((s) => (
            <label key={s} className="small"><input type="checkbox" checked={f.divisiones.includes(s)} onChange={() => toggle("divisiones", s)} /> {s}</label>))}</div></div>
          <div className="grid grid-2">
            <div className="field"><label htmlFor="c-s">Semillas por configuración</label><input id="c-s" type="number" min={1} max={50} value={f.n_semillas} onChange={(e) => setF({ ...f, n_semillas: Number(e.target.value) })} /></div>
            <label className="small" style={{ alignSelf: "end" }}><input type="checkbox" checked={f.ablacion} onChange={(e) => setF({ ...f, ablacion: e.target.checked })} /> Estudio de ablación</label>
          </div>
          <p className="small" style={{ margin: 0 }}>Experimentos previstos: <strong>{preview}</strong>{preview > 1000 ? " — supera el máximo de 1.000" : ""}</p>
          <div><button className="btn" disabled={busy || preview > 1000}>{busy ? "Creando…" : "Crear campaña (no se ejecuta)"}</button></div>
          <ErrorText error={error} />
        </form>
        <div className="card">
          <h2>Campañas</h2>
          {list.loading && !list.data && <Loading />}<ErrorText error={list.error} />
          {list.data && list.data.length === 0 && <EmptyState title="Sin campañas" icon="activity">Cree la primera con el formulario.</EmptyState>}
          <ul className="feed">{list.data?.map((c) => (
            <li key={c.id} onClick={() => setSel(c.id)} style={{ cursor: "pointer" }}>
              <div className="feed-main"><div className="feed-title">{c.nombre}</div>
                <div className="feed-meta">{c.hechos + c.fallidos}/{c.total} · {fmtDate(c.creada)}</div></div>
              <span className={`badge ${STATE_CLS[c.estado] ?? "badge-dev"}`}>{c.estado}</span>
            </li>
          ))}</ul>
        </div>
      </div>
      {sel && <CampaignDetail key={sel} id={sel} onChange={list.reload} />}
    </div>
  );
}

import { useState } from "react";
import { fmtDate, post, session } from "../services/api";
import { useApi } from "../services/useApi";
import { EmptyState } from "./EmptyState";
import { ErrorText, Loading } from "./Notice";

/* Paneles de NEURO LAB: Dataset Lab (registro y licencias) y Agente (historial y memoria). */

interface Ds { id: string; titulo: string; tipo: string; simulado: boolean; validacion: string; calidad: string; sha256: string | null;
  bytes: number | null; recibido: string; fuente: string | null }
interface Src { id: string; nombre: string; tipo: string; licencia: string; terminos_revisados: boolean; url: string; notas: string }

export function DatasetLab() {
  const reg = useApi<{ datasets: Ds[]; fuentes: Src[] }>("/api/lab/datasets");
  const isAdmin = session.user()?.role_key === "admin";
  const [edit, setEdit] = useState<{ id: string; licencia: string; revisada: boolean; notas: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    if (!edit) return;
    setError(null);
    try { await post(`/api/lab/sources/${edit.id}/license`, { licencia: edit.licencia, terminos_revisados: edit.revisada, notas: edit.notas }); setEdit(null); reg.reload(); }
    catch (e) { setError((e as Error).message); }
  }
  if (!reg.data) return reg.error ? <ErrorText error={reg.error} /> : <Loading what="registro de datasets" />;
  const d = reg.data;
  return (
    <div className="stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <p className="small muted" style={{ margin: 0 }}>{d.datasets.length} datasets · {d.datasets.filter((x) => x.simulado).length} simulados ·
          {" "}{d.fuentes.filter((f) => !f.terminos_revisados).length} fuentes con licencia sin revisar</p>
        <a className="btn" href="#/neurodata">Cargar datos en NEURODATA</a>
      </div>
      <div className="card"><h2>Fuentes y licencias</h2>
        <div className="table-wrap"><table>
          <thead><tr><th>Fuente</th><th>Tipo</th><th>Licencia</th><th>Revisada</th>{isAdmin && <th />}</tr></thead>
          <tbody>{d.fuentes.map((f) => (
            <tr key={f.id}><td>{f.nombre}</td><td>{f.tipo}</td><td className="small">{f.licencia}</td>
              <td><span className={`badge ${f.terminos_revisados ? "badge-ok" : "badge-mid"}`}>{f.terminos_revisados ? "sí" : "pendiente"}</span></td>
              {isAdmin && <td><button className="btn btn-ghost" style={{ padding: "3px 10px" }}
                onClick={() => setEdit({ id: f.id, licencia: f.licencia, revisada: f.terminos_revisados, notas: "" })}>Revisar</button></td>}</tr>
          ))}</tbody>
        </table></div>
        {edit && (
          <div className="stack" style={{ marginTop: 12 }}>
            <div className="field"><label htmlFor="l-l">Licencia</label><input id="l-l" value={edit.licencia} maxLength={128} onChange={(e) => setEdit({ ...edit, licencia: e.target.value })} /></div>
            <div className="field"><label htmlFor="l-n">Nota de revisión (dónde se verificó)</label><input id="l-n" value={edit.notas} onChange={(e) => setEdit({ ...edit, notas: e.target.value })} /></div>
            <label className="small"><input type="checkbox" checked={edit.revisada} onChange={(e) => setEdit({ ...edit, revisada: e.target.checked })} /> Términos revisados (permite p. ej. subir a Storage)</label>
            <div className="row"><button className="btn" onClick={save}>Guardar revisión</button><button className="btn btn-ghost" onClick={() => setEdit(null)}>Cancelar</button></div>
            <ErrorText error={error} />
          </div>
        )}
      </div>
      <div className="card"><h2>Registro de datasets</h2>
        {d.datasets.length === 0 ? <EmptyState title="Sin datasets" icon="data">Cárguelos en NEURODATA.</EmptyState> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Dataset</th><th>Tipo</th><th>Origen</th><th>Validación</th><th>Fuente</th><th>SHA-256</th><th>Recibido</th></tr></thead>
            <tbody>{d.datasets.map((x) => (
              <tr key={x.id}><td>{x.titulo || x.id.slice(0, 8)}</td><td>{x.tipo}</td>
                <td><span className={`badge ${x.simulado ? "badge-sim" : "badge-ok"}`}>{x.simulado ? "SIMULADO" : "REAL"}</span></td>
                <td>{x.validacion}</td><td className="small">{x.fuente ?? "—"}</td>
                <td><code>{x.sha256 ? `${x.sha256.slice(0, 10)}…` : "—"}</code></td><td className="small">{fmtDate(x.recibido)}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </div>
    </div>
  );
}

interface Exec { id: string; fecha: string; solicitud: string; estado: string; duracion_ms: number | null;
  pasos: { n: number; herramienta: string; estado: string; confianza: number }[] }
interface Mem { id: string; texto: string; fecha: string }

export function AgentPanel() {
  const ex = useApi<Exec[]>("/api/neurovoice/agent/executions?limit=40");
  const mem = useApi<Mem[]>("/api/neurovoice/agent/memory");
  const prov = useApi<{ activo: string; proveedores: { key: string; name: string; configured: boolean; active: boolean; cost: string; note: string }[] }>("/api/neurovoice/agent/provider");
  async function forget(id: string) { await post(`/api/neurovoice/agent/memory/${id}/delete`); mem.reload(); }
  return (
    <div className="stack">
      <div className="grid grid-2">
        <div className="card"><h2>Cerebro del agente</h2>
          {prov.data?.proveedores.map((p) => (
            <p key={p.key} className="small" style={{ margin: "4px 0" }}><span className={`badge ${p.active ? "badge-ok" : "badge-dev"}`}>{p.active ? "activo" : "inactivo"}</span>{" "}
              <strong>{p.name}</strong> · {p.cost}<br /><span className="muted">{p.note}</span></p>))}
        </div>
        <div className="card"><h2>Memoria de proyecto</h2>
          <p className="small muted">Diga «NEURO, recuerda que…», «¿qué recuerdas?» u «olvida…». Nunca guarda claves ni contraseñas.</p>
          {mem.data && mem.data.length === 0 && <p className="small muted">Vacía.</p>}
          <ul className="feed">{mem.data?.map((m) => (
            <li key={m.id}><div className="feed-main"><div className="feed-title">{m.texto}</div><div className="feed-meta">{fmtDate(m.fecha)}</div></div>
              <button className="btn btn-ghost" style={{ padding: "2px 10px" }} onClick={() => forget(m.id)}>Olvidar</button></li>))}</ul>
        </div>
      </div>
      <div className="card"><h2>Historial de ejecuciones del agente</h2>
        {ex.loading && !ex.data && <Loading />}<ErrorText error={ex.error} />
        {ex.data && ex.data.length === 0 && <p className="small muted">El agente aún no ha ejecutado órdenes.</p>}
        {ex.data && ex.data.length > 0 && (
          <div className="table-wrap"><table>
            <thead><tr><th>Fecha</th><th>Orden</th><th>Plan (herramienta · estado)</th><th>Estado</th><th>ms</th></tr></thead>
            <tbody>{ex.data.map((e) => (
              <tr key={e.id}><td className="small">{fmtDate(e.fecha)}</td><td>{e.solicitud}</td>
                <td className="small">{e.pasos.map((p) => `${p.herramienta.replaceAll("_", " ")} · ${p.estado.toLowerCase()}`).join(" → ")}</td>
                <td><span className={`badge ${e.estado === "COMPLETED" ? "badge-ok" : e.estado === "FAILED" ? "badge-high" : "badge-mid"}`}>{e.estado}</span></td>
                <td className="small">{e.duracion_ms ?? "—"}</td></tr>))}</tbody>
          </table></div>
        )}
      </div>
    </div>
  );
}

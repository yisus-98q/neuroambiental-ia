import { useState } from "react";
import { EmptyState } from "../components/EmptyState";
import { Icon } from "../components/Icon";
import { ErrorText, Loading, Notice } from "../components/Notice";
import { VoiceNotes } from "../components/VoiceNotes";
import { fmtDate } from "../services/api";
import { setResearch, useResearch } from "../services/research";
import { useApi } from "../services/useApi";
import { ModulePage } from "./ModulePage";
import { NeurodataPage } from "./NeurodataPage";
import { ReportsPage } from "./SystemPages";
import { TrainingCenter } from "./TrainingCenter";

/* NEURO LAB: espacio único de analítica e investigación. No duplica módulos: integra las vistas existentes
   (NEURODATA, Training Center, Validación, Informes, Voice Notes) y añade registros de solo lectura. */

const VIEWS = [
  ["overview", "Overview", "chart"], ["datasets", "Dataset Lab", "data"], ["training", "Training Lab", "brain"],
  ["experimentos", "Experiment Manager", "activity"], ["validacion", "Validation Lab", "check"],
  ["modelos", "Model Registry", "cube"], ["notebooks", "Notebook Lab", "report"], ["voz", "Voice Notes", "mic"],
  ["3d", "NEURO 3D Lab", "terrain"], ["informes", "Reports", "report"], ["hardware", "Hardware", "bolt"],
] as const;

interface RunRow { id: string; tipo: string; modulo: string; estado: string; inicio: string; duracion_s: number | null }
interface Overview {
  datasets: { total: number; reales: number; simulados: number };
  ejecuciones: { por_estado: Record<string, number>; total: number };
  trabajo_en_curso: { nombre: string; progreso?: number; duracion_s: number } | null;
  cola: { pendientes: number; nota: string };
  modelos: { por_estado: Record<string, number>; total: number; validados: number };
  validacion: { experimentos: number; por_estado: Record<string, number> };
  voice_notes_propias: number;
  recientes: RunRow[];
  errores: { id: string; tipo: string; modulo: string; inicio: string; detalle: string }[];
}

function Stat({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return <div className="card kpi-card"><div className="kpi-label">{label}</div><div className="kpi">{value}</div>{sub && <div className="kpi-sub">{sub}</div>}</div>;
}

function RunsTable({ rows }: { rows: RunRow[] }) {
  if (rows.length === 0) return <p className="muted small">Sin ejecuciones registradas.</p>;
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>Inicio</th><th>Tipo</th><th>Módulo</th><th>Estado</th><th>Duración</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.id}><td>{fmtDate(r.inicio)}</td><td>{r.tipo.replaceAll("_", " ")}</td><td>{r.modulo}</td>
          <td><span className={`badge ${r.estado === "ok" ? "badge-ok" : r.estado === "error" ? "badge-high" : "badge-partial"}`}>{r.estado}</span></td>
          <td>{r.duracion_s != null ? `${r.duracion_s} s` : "—"}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

function OverviewView() {
  const o = useApi<Overview>("/api/lab/overview");
  if (o.error) return <ErrorText error={o.error} />;
  if (!o.data) return <Loading what="estado de NEURO LAB" />;
  const d = o.data;
  return (
    <div className="stack">
      <div className="grid grid-4">
        <Stat label="Datasets" value={d.datasets.total} sub={`${d.datasets.reales} reales · ${d.datasets.simulados} simulados`} />
        <Stat label="Ejecuciones" value={d.ejecuciones.total} sub={Object.entries(d.ejecuciones.por_estado).map(([k, v]) => `${k} ${v}`).join(" · ") || "ninguna"} />
        <Stat label="Modelos registrados" value={d.modelos.total} sub={`${d.modelos.validados} validados`} />
        <Stat label="Experimentos de validación" value={d.validacion.experimentos}
          sub={Object.entries(d.validacion.por_estado).map(([k, v]) => `${k} ${v}`).join(" · ") || "ninguno"} />
      </div>
      <div className="grid grid-2">
        <div className="card">
          <h2>Trabajo en curso y cola</h2>
          {d.trabajo_en_curso ? <p className="small"><strong>{d.trabajo_en_curso.nombre}</strong> · {d.trabajo_en_curso.duracion_s} s
            {d.trabajo_en_curso.progreso != null ? ` · ${Math.round(d.trabajo_en_curso.progreso * 100)} %` : ""}</p>
            : <p className="small muted">Ningún trabajo pesado en ejecución.</p>}
          <p className="small muted" style={{ marginBottom: 0 }}>{d.cola.nota}</p>
        </div>
        <div className="card">
          <h2>Errores recientes</h2>
          {d.errores.length === 0 ? <p className="small muted">Ninguna ejecución terminó con error.</p> : (
            <ul className="feed">{d.errores.map((e) => (
              <li key={e.id}><span className="feed-dot fail" /><div className="feed-main"><div className="feed-title">{e.tipo} · {e.modulo}</div>
                <div className="feed-meta">{fmtDate(e.inicio)}{e.detalle ? ` · ${e.detalle}` : ""}</div></div></li>
            ))}</ul>
          )}
        </div>
      </div>
      <div className="card"><h2>Actividad reciente del laboratorio</h2><RunsTable rows={d.recientes} /></div>
    </div>
  );
}

function ExperimentsView() {
  const runs = useApi<RunRow[]>("/api/lab/runs?limit=100");
  return (
    <div className="stack">
      <Notice kind="info">
        El gestor de campañas (hasta 1.000 experimentos en cola, con pausa, reanudación y checkpoints) es la siguiente etapa.
        Por ahora se muestra el historial real de ejecuciones. Una campaña nunca ejecutará 1.000 trabajos a la vez.
      </Notice>
      <div className="card"><h2>Historial de ejecuciones</h2>
        {runs.loading && !runs.data && <Loading />}<ErrorText error={runs.error} />{runs.data && <RunsTable rows={runs.data} />}</div>
    </div>
  );
}

interface ModelRow { id: string; nombre: string; modulo: string; algoritmo: string; version: string; estado: string; tarea: string | null;
  entrenado_con_simulados: boolean; sha256: string | null; entrenado: string | null; evidencia_validacion: string }

function ModelsView() {
  const m = useApi<ModelRow[]>("/api/lab/models");
  return (
    <div className="card">
      <h2>Model Registry</h2>
      {m.loading && !m.data && <Loading />}<ErrorText error={m.error} />
      {m.data && m.data.length === 0 && <EmptyState title="No hay modelos registrados" icon="cube">Los modelos entrenados en el Training Lab aparecerán aquí con su estado y evidencia.</EmptyState>}
      {m.data && m.data.length > 0 && (
        <div className="table-wrap"><table>
          <thead><tr><th>Modelo</th><th>Módulo</th><th>Algoritmo</th><th>Versión</th><th>Estado</th><th>Datos</th><th>Entrenado</th></tr></thead>
          <tbody>{m.data.map((r) => (
            <tr key={r.id}><td>{r.nombre}</td><td>{r.modulo}</td><td>{r.algoritmo || "—"}</td><td>{r.version}</td>
              <td><span className={`badge ${r.estado === "validado" ? "badge-ok" : "badge-dev"}`}>{r.estado}</span></td>
              <td>{r.entrenado_con_simulados ? <span className="badge badge-sim">con simulados</span> : "reales"}</td>
              <td>{r.entrenado ? fmtDate(r.entrenado) : "—"}</td></tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="small muted" style={{ marginBottom: 0 }}>Un modelo solo figura «validado» con evidencia escrita y aprobación en el Validation Lab.</p>
    </div>
  );
}

function NotebooksView() {
  const n = useApi<{ carpeta: string; items: { nombre: string; bytes: number; sha256: string; modificado: string }[]; nota: string }>("/api/lab/notebooks");
  return (
    <div className="card">
      <h2>Notebook Lab</h2>
      {n.loading && !n.data && <Loading />}<ErrorText error={n.error} />
      {n.data && n.data.items.length === 0 && <EmptyState title="No hay notebooks en este repositorio" icon="report">Coloque los .ipynb en la carpeta {n.data.carpeta}; aparecerán aquí con su SHA-256.</EmptyState>}
      {n.data && n.data.items.length > 0 && (
        <div className="table-wrap"><table><thead><tr><th>Notebook</th><th>Tamaño</th><th>Modificado</th><th>SHA-256</th></tr></thead>
          <tbody>{n.data.items.map((i) => <tr key={i.nombre}><td>{i.nombre}</td><td>{(i.bytes / 1024).toFixed(1)} KB</td><td>{fmtDate(i.modificado)}</td><td><code>{i.sha256.slice(0, 12)}…</code></td></tr>)}</tbody>
        </table></div>
      )}
      {n.data && <p className="small muted" style={{ marginBottom: 0 }}>{n.data.nota}</p>}
    </div>
  );
}

interface Hw { perfil: { name: string; description: string }; ram_total_gb: number; ram_disponible_gb: number; proceso_actual_mb: number;
  proceso_pico_mb: number; cpu_hilos: number; disco_total_gb: number; disco_libre_gb: number; nota_gpu: string; trabajo_en_curso: unknown }

function HardwareView() {
  const h = useApi<Hw>("/api/lab/hardware");
  if (h.error) return <ErrorText error={h.error} />;
  if (!h.data) return <Loading what="recursos" />;
  const d = h.data;
  return (
    <div className="stack">
      <div className="grid grid-4">
        <Stat label="Perfil" value={d.perfil.name} sub={d.perfil.description} />
        <Stat label="RAM libre" value={`${d.ram_disponible_gb} GB`} sub={`de ${d.ram_total_gb} GB`} />
        <Stat label="CPU" value={`${d.cpu_hilos} hilos`} sub={d.nota_gpu} />
        <Stat label="Disco libre" value={`${d.disco_libre_gb} GB`} sub={`de ${d.disco_total_gb} GB`} />
      </div>
      <div className="card"><p className="small" style={{ margin: 0 }}>Proceso del servidor: {d.proceso_actual_mb} MB (pico {d.proceso_pico_mb} MB).
        Los trabajos pesados se ejecutan de uno en uno y se rechazan si no hay memoria suficiente.</p></div>
    </div>
  );
}

function View({ view }: { view: string }) {
  switch (view) {
    case "datasets": return <NeurodataPage />;
    case "training": return <TrainingCenter />;
    case "experimentos": return <ExperimentsView />;
    case "validacion": return <ModulePage moduleKey="validation" />;
    case "modelos": return <ModelsView />;
    case "notebooks": return <NotebooksView />;
    case "voz": return <VoiceNotes />;
    case "3d": return (
      <div className="grid grid-2">
        <a className="card lab-link" href="#/modulo/neuro3d"><Icon name="cube" size={26} /><div><h2>NEURO 3D LAB</h2><p className="small muted">DEM, escenarios heurísticos, flujo D8, NDVI y cambios.</p></div></a>
        <a className="card lab-link" href="#/simulador"><Icon name="terrain" size={26} /><div><h2>Simulador territorial 3D</h2><p className="small muted">Caída de rocas (masa concentrada), escenarios A–D, obstáculos y reproducción.</p></div></a>
      </div>
    );
    case "informes": return <ReportsPage />;
    case "hardware": return <HardwareView />;
    default: return <OverviewView />;
  }
}

export function NeuroLab({ route }: { route: string }) {
  const rs = useResearch();
  const view = route.split("/")[2] || "overview";
  const [busy, setBusy] = useState(false);

  if (!rs.loaded) return <Loading what="permisos" />;
  if (!rs.puede_activar) return (
    <EmptyState title="NEURO LAB requiere el rol analista o administrador" icon="flask">
      Solicite acceso al administrador. El Modo Analítica e Investigación no concede permisos por sí mismo.
    </EmptyState>
  );
  if (!rs.research_mode) return (
    <EmptyState title="Active el Modo Analítica e Investigación" icon="flask"
      action={<button className="btn" disabled={busy} onClick={() => { setBusy(true); setResearch(true).catch(() => {}).finally(() => setBusy(false)); }}>Activar modo</button>}>
      NEURO LAB reúne datasets, entrenamiento, experimentos, validación, modelos, notebooks, Voice Notes, simulación 3D, informes y recursos.
    </EmptyState>
  );

  return (
    <div className="stack">
      <div><p className="eyebrow">Analítica e investigación</p><h1>NEURO LAB</h1></div>
      <nav className="lab-tabs" aria-label="Vistas de NEURO LAB">
        {VIEWS.map(([k, label, icon]) => (
          <a key={k} href={`#/lab/${k}`} className={view === k ? "active" : ""} aria-current={view === k ? "page" : undefined}>
            <Icon name={icon} size={15} />{label}
          </a>
        ))}
      </nav>
      <View key={view} view={view} />
    </div>
  );
}

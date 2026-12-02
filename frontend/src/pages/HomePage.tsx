import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { EmptyState } from "../components/EmptyState";
import { Icon } from "../components/Icon";
import { JobsPanel } from "../components/JobsPanel";
import { ErrorText, Loading } from "../components/Notice";
import { fmtDate } from "../services/api";
import type { Alert, Dashboard, Layer } from "../services/types";
import { useApi } from "../services/useApi";

const TerritorialMap = lazy(() => import("../maps/TerritorialMap"));

interface RunRow { id: string; tipo: string; modulo: string; estado: string; inicio: string; duracion_s: number | null }
interface Overview {
  datasets: { por_tipo: Record<string, { reales: number; simulados: number }> };
  modelos: { por_estado: Record<string, number>; validados: number };
  validacion_cientifica: { experimentos: number; por_estado: Record<string, number> };
  actividad_reciente: RunRow[];
  recursos: { ram_total_gb: number; ram_disponible_gb: number; trabajo_en_curso: { nombre: string; progreso?: number } | null };
}

const LEVELS = [
  { k: "alto", label: "Alto", color: "var(--red-500)" },
  { k: "medio", label: "Medio", color: "var(--amber-500)" },
  { k: "bajo", label: "Bajo", color: "var(--green-500)" },
] as const;
const TABS = ["Registro de eventos", "Entrenamiento", "Simulaciones", "Alertas"] as const;
type Tab = typeof TABS[number];

function ago(iso: string, now: number): string {
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000);
  if (s < 60) return "Hace un momento";
  if (s < 3600) return `Hace ${Math.round(s / 60)} min`;
  if (s < 86400) return `Hace ${Math.round(s / 3600)} h`;
  return `Hace ${Math.round(s / 86400)} d`;
}
const hhmm = (iso: string) => new Date(iso).toLocaleTimeString("es-PE", { hour: "2-digit", minute: "2-digit" });
const sum = (o: Record<string, number> | undefined) => Object.values(o ?? {}).reduce((a, b) => a + b, 0);

function Donut({ parts, total }: { parts: { value: number; color: string }[]; total: number }) {
  const r = 52, c = 2 * Math.PI * r;
  let off = 0;
  return (
    <svg viewBox="0 0 140 140" width="140" height="140" role="img" aria-label="Distribución de alertas por nivel">
      <circle cx="70" cy="70" r={r} fill="none" stroke="var(--gray-100)" strokeWidth="12" />
      {total > 0 && parts.map((p, i) => {
        const len = (p.value / total) * c;
        const el = <circle key={i} cx="70" cy="70" r={r} fill="none" stroke={p.color} strokeWidth="12"
          strokeDasharray={`${len} ${c - len}`} strokeDashoffset={-off} transform="rotate(-90 70 70)" strokeLinecap="butt" />;
        off += len;
        return el;
      })}
      <text x="70" y="68" textAnchor="middle" fontSize="28" fontWeight="650" fill="var(--text-strong)">{total}</text>
      <text x="70" y="88" textAnchor="middle" fontSize="11" fill="var(--text-muted)">alertas</text>
    </svg>
  );
}

/** Inicio: panel territorial. Todas las cifras vienen del sistema; si faltan datos, se muestra un estado vacío. */
export function HomePage() {
  const dash = useApi<Dashboard>("/api/dashboard");
  const ov = useApi<Overview>("/api/neurocore/overview");
  const layers = useApi<Layer[]>("/api/neurodata/layers");
  const alertsGeo = useApi<GeoJSON.FeatureCollection>("/api/alerts/geojson");
  const latest = useApi<Alert[]>("/api/alerts?limit=6");
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [layersOpen, setLayersOpen] = useState(false);
  const [tab, setTab] = useState<Tab>("Registro de eventos");
  const [now, setNow] = useState(() => Date.now());
  const menuRef = useRef<HTMLDivElement>(null);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 60_000); return () => clearInterval(t); }, []);
  useEffect(() => {
    if (!layersOpen) return;
    const close = (e: MouseEvent) => { if (!menuRef.current?.contains(e.target as Node)) setLayersOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [layersOpen]);

  const all = layers.data ?? [];
  const visible = useMemo(() => new Set(all.filter((l) => !hidden.has(l.record_id)).map((l) => l.record_id)), [all, hidden]);
  const d = dash.data;
  const o = ov.data;
  const runs = o?.actividad_reciente ?? [];
  const realDatasets = Object.values(o?.datasets.por_tipo ?? {}).reduce((a, t) => a + t.reales, 0);
  const simDatasets = Object.values(o?.datasets.por_tipo ?? {}).reduce((a, t) => a + t.simulados, 0);
  const nModels = sum(o?.modelos.por_estado);
  const job = o?.recursos.trabajo_en_curso;
  const maxDur = Math.max(1, ...runs.map((r) => r.duracion_s ?? 0));

  const rows: { t: string; color: string; text: string }[] = (() => {
    if (tab === "Registro de eventos") return (d?.recent_activity ?? []).map((a) => ({ t: a.at, color: a.success ? "var(--green-500)" : "var(--red-500)",
      text: `${a.action.replaceAll("_", " ")}${a.target_type ? ` · ${a.target_type}` : ""}${a.success ? "" : " (fallido)"}` }));
    const runRow = (r: RunRow) => ({ t: r.inicio, color: r.estado === "ok" ? "var(--green-500)" : r.estado === "error" ? "var(--red-500)" : "var(--tech-400)",
      text: `${r.tipo.replaceAll("_", " ")} · ${r.modulo} · ${r.estado}${r.duracion_s != null ? ` · ${r.duracion_s} s` : ""}` });
    if (tab === "Entrenamiento") return runs.filter((r) => r.modulo === "neurotraining" || r.tipo.includes("entren")).map(runRow);
    if (tab === "Simulaciones") return runs.filter((r) => ["simulator", "neuro3d", "simulation"].includes(r.modulo)).map(runRow);
    return (latest.data ?? []).map((a) => ({ t: a.created_at, color: a.level === "alto" ? "var(--red-500)" : a.level === "medio" ? "var(--amber-500)" : "var(--green-500)",
      text: `Alerta experimental: ${a.title}${a.is_simulated ? " (SIMULADA)" : ""}` }));
  })();

  return (
    <div className="stack">
      <ErrorText error={dash.error ?? ov.error} />

      <div className="kpi-row">
        <div className="card kpi-tile">
          <span className="kpi-icon"><Icon name="data" size={26} /></span>
          <div><div className="kpi-name">Datasets</div><div className="kpi">{o ? realDatasets + simDatasets : "—"}</div>
            <div className="kpi-sub">{o ? `${realDatasets} reales · ${simDatasets} simulados` : "Cargando…"}</div></div>
        </div>
        <div className="card kpi-tile">
          <span className="kpi-icon"><Icon name="chart" size={26} /></span>
          <div><div className="kpi-name">Experimentos</div><div className="kpi">{o ? o.validacion_cientifica.experimentos : "—"}</div>
            <div className="kpi-sub">Validación científica</div></div>
        </div>
        <div className="card kpi-tile">
          <span className="kpi-icon"><Icon name="cube" size={26} /></span>
          <div><div className="kpi-name">Modelos</div><div className="kpi">{o ? nModels : "—"}</div>
            <div className="kpi-sub">{o ? `${o.modelos.validados} validados` : "Cargando…"}</div></div>
        </div>
        <div className="card kpi-tile">
          <span className="kpi-icon"><Icon name="settings" size={26} /></span>
          <div><div className="kpi-name">Procesamiento</div><div className="kpi kpi-sm">{!o ? "—" : job ? "En curso" : "Libre"}</div>
            <div className="kpi-sub">{o ? (job ? job.nombre : <><span className="live-dot" /> RAM libre {o.recursos.ram_disponible_gb} de {o.recursos.ram_total_gb} GB</>) : "Cargando…"}</div></div>
        </div>
        <div className="card kpi-spark" title="Duración de las últimas ejecuciones registradas (segundos)">
          <div className="kpi-name">Últimas ejecuciones</div>
          {runs.length === 0 ? <p className="small muted" style={{ margin: 0 }}>Sin ejecuciones registradas.</p> : (
            <svg viewBox="0 0 120 40" preserveAspectRatio="none" className="spark" aria-hidden>
              <polyline fill="none" stroke="var(--accent)" strokeWidth="1.6"
                points={[...runs].reverse().map((r, i, arr) => `${(i / Math.max(1, arr.length - 1)) * 120},${38 - ((r.duracion_s ?? 0) / maxDur) * 34}`).join(" ")} />
            </svg>
          )}
          <div className="kpi-sub">{runs.length} ejecuciones · duración relativa</div>
        </div>
      </div>

      <div className="home-main">
        <div className="card home-map">
          <div className="card-head">
            <h2 className="title-icon"><Icon name="pin" size={20} /> Mapa Territorial – Perú</h2>
            <div className="row" style={{ flexWrap: "nowrap" }}>
              <div className="dropdown" ref={menuRef}>
                <button className="pill-btn" onClick={() => setLayersOpen((v) => !v)} aria-expanded={layersOpen}>
                  <Icon name="layers" size={15} /> Capas <Icon name="chevron" size={13} />
                </button>
                {layersOpen && (
                  <div className="dropdown-menu" role="menu">
                    {all.length === 0 && <p className="small muted" style={{ margin: 6 }}>No hay capas cargadas.</p>}
                    {all.map((l) => (
                      <label key={l.record_id} className="dropdown-item">
                        <input type="checkbox" checked={!hidden.has(l.record_id)} onChange={() => setHidden((h) => {
                          const n = new Set(h); if (n.has(l.record_id)) n.delete(l.record_id); else n.add(l.record_id); return n; })} />
                        <span>{l.title}</span>{l.is_simulated && <span className="badge badge-sim">SIM</span>}
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <a className="pill-btn" href="#/mapa" aria-label="Abrir mapa completo" title="Mapa completo"><Icon name="fullscreen" size={15} /></a>
            </div>
          </div>
          <div className="map-stage">
            <Suspense fallback={<Loading what="mapa" />}>
              <TerritorialMap compact layers={all} visible={visible} alerts={alertsGeo.data} />
            </Suspense>
            <div className="map-overlay map-legend">
              {LEVELS.map((l) => <div key={l.k}><span className="legend-dot" style={{ background: l.color }} />Alerta {l.label.toLowerCase()}</div>)}
              <div><span className="legend-dot" style={{ background: "var(--tech-400)" }} />Registros de datos</div>
            </div>
            <div className="map-overlay map-info">
              <div><Icon name="geo" size={18} /><span><small>Área analizada</small>Perú</span></div>
              <div><Icon name="layers" size={18} /><span><small>Capas visibles</small>{visible.size} de {all.length}</span></div>
              <div><Icon name="clock" size={18} /><span><small>Última actividad</small>{d?.recent_activity[0] ? fmtDate(d.recent_activity[0].at) : "—"}</span></div>
            </div>
          </div>
        </div>

        <div className="home-side">
          <JobsPanel compact />
          <div className="card">
            <div className="card-head"><h2 className="title-icon"><Icon name="shield" size={20} /> Alertas por nivel</h2>
              <a href="#/alertas" className="link-accent">Ver →</a></div>
            {!d ? <Loading what="alertas" /> : d.alerts.total === 0 ? (
              <EmptyState title="Sin alertas registradas" icon="alert">Las alertas experimentales aparecerán aquí con su nivel y estado de validación.</EmptyState>
            ) : (
              <div className="donut-row">
                <Donut total={d.alerts.total} parts={LEVELS.map((l) => ({ value: d.alerts.by_level[l.k] ?? 0, color: l.color }))} />
                <ul className="donut-legend">{LEVELS.map((l) => (
                  <li key={l.k}><span className="legend-dot sq" style={{ background: l.color }} />{l.label}
                    <strong>{(((d.alerts.by_level[l.k] ?? 0) / d.alerts.total) * 100).toFixed(1)}%</strong></li>
                ))}</ul>
              </div>
            )}
            {d && d.alerts.total > 0 && <p className="small muted" style={{ margin: "8px 0 0" }}>Experimentales: no son avisos oficiales. Sin validar: {d.alerts.by_status.no_validada ?? 0}.</p>}
          </div>

          <div className="card">
            <div className="card-head"><h2 className="title-icon"><Icon name="bolt" size={20} /> Actividad reciente</h2>
              <a href="#/neurocore" className="link-accent">Ver todo →</a></div>
            {d && d.recent_activity.length === 0 && <p className="muted small">Sin actividad registrada.</p>}
            <ul className="feed">{d?.recent_activity.slice(0, 4).map((a, i) => (
              <li key={i}>
                <span className={`feed-dot${a.success ? "" : " fail"}`} style={{ marginTop: 5 }} />
                <div className="feed-main"><div className="feed-title">{a.action.replaceAll("_", " ")}{a.target_type ? ` · ${a.target_type}` : ""}</div></div>
                <span className="feed-meta" style={{ whiteSpace: "nowrap" }}>{ago(a.at, now)}</span>
              </li>
            ))}</ul>
          </div>
        </div>
      </div>

      <div className="card tabs-card">
        <div className="tabs" role="tablist">
          {TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>{t}</button>)}
        </div>
        <div className="tabs-body">
          <ul className="event-list">
            {rows.length === 0 && <li className="muted">Sin registros en esta categoría.</li>}
            {rows.slice(0, 5).map((r, i) => (
              <li key={i}><span className="legend-dot" style={{ background: r.color }} /><span className="ev-time">{hhmm(r.t)}</span><span className="ev-text">{r.text}</span></li>
            ))}
          </ul>
          {runs.length > 0 && (
            <div className="bars-v" title="Duración de las últimas ejecuciones (más antigua a la izquierda)" aria-hidden>
              {[...runs].reverse().map((r) => <span key={r.id} style={{ height: `${Math.max(6, ((r.duracion_s ?? 0) / maxDur) * 100)}%` }} />)}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

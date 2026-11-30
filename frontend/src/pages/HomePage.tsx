import { lazy, Suspense, useMemo } from "react";
import { LevelBadge } from "../components/Badges";
import { EmptyState } from "../components/EmptyState";
import { ErrorText, Loading } from "../components/Notice";
import { fmtDate } from "../services/api";
import type { Alert, Dashboard, Layer } from "../services/types";
import { useApi } from "../services/useApi";

const TerritorialMap = lazy(() => import("../maps/TerritorialMap"));

const QUICK = [
  ["#/neurodata", "Cargar datos"], ["#/alertas", "Registrar alerta"], ["#/mapa", "Mapa completo"],
  ["#/neurovoice", "NEUROVOICE"], ["#/neurocore", "NEUROCORE"],
];
const STATUS_TXT: Record<string, string> = {
  no_validada: "sin validar", en_revision: "en revisión", validada: "validada", descartada: "descartada",
};
const LEVEL_COLOR: Record<string, string> = { alto: "var(--red-500)", medio: "var(--amber-500)", bajo: "var(--green-500)" };
const MOD_COLOR: Record<string, string> = { operativo: "var(--green-500)", parcial: "var(--tech-400)", en_desarrollo: "var(--gray-300)" };
const MOD_TXT: Record<string, string> = { operativo: "Operativos", parcial: "Parciales", en_desarrollo: "En desarrollo" };

function pct(n: number, total: number) { return total > 0 ? `${(100 * n) / total}%` : "0%"; }

/** Inicio: panel territorial compacto. Todas las cifras vienen de la base local; si faltan datos se dice. */
export function HomePage() {
  const dash = useApi<Dashboard>("/api/dashboard");
  const layers = useApi<Layer[]>("/api/neurodata/layers");
  const alertsGeo = useApi<GeoJSON.FeatureCollection>("/api/alerts/geojson");
  const latest = useApi<Alert[]>("/api/alerts?limit=5");
  const visible = useMemo(() => new Set((layers.data ?? []).map((l) => l.record_id)), [layers.data]);
  const d = dash.data;

  const modCounts = useMemo(() => {
    const c: Record<string, number> = { operativo: 0, parcial: 0, en_desarrollo: 0 };
    d?.modules.forEach((m) => { c[m.status] = (c[m.status] ?? 0) + 1; });
    return c;
  }, [d]);
  const nMods = d?.modules.length ?? 0;
  const byType = Object.entries(d?.records.by_type ?? {}).sort((a, b) => b[1] - a[1]).slice(0, 6);
  const maxType = Math.max(1, ...byType.map(([, n]) => n));

  return (
    <div className="stack">
      <div className="home-head">
        <div>
          <p className="eyebrow">Panel territorial · Perú</p>
          <h1>Inicio</h1>
        </div>
        {d && (
          <div className="row">
            <span className="chip"><span className={`dot ${modCounts.operativo === nMods ? "ok" : "warn"}`} />
              {modCounts.operativo}/{nMods} módulos operativos</span>
            <span className="chip"><span className="dot ok" />{d.sources.length} fuentes</span>
            <span className="chip"><span className={`dot ${(d.alerts.by_status.no_validada ?? 0) > 0 ? "warn" : "ok"}`} />
              {d.alerts.by_status.no_validada ?? 0} alertas sin validar</span>
          </div>
        )}
      </div>

      <ErrorText error={dash.error} />
      {!d && dash.loading && <Loading what="indicadores" />}

      {d && (
        <div className="grid grid-4">
          <div className="card kpi-card">
            <div className="kpi-label">Alertas experimentales</div>
            <div className="kpi">{d.alerts.total}</div>
            <div className="meter" aria-hidden>
              {(["alto", "medio", "bajo"] as const).map((l) => (
                <span key={l} style={{ width: pct(d.alerts.by_level[l] ?? 0, d.alerts.total), background: LEVEL_COLOR[l] }} />
              ))}
            </div>
            <div className="kpi-sub">Alto {d.alerts.by_level.alto ?? 0} · Medio {d.alerts.by_level.medio ?? 0} · Bajo {d.alerts.by_level.bajo ?? 0}</div>
          </div>
          <div className="card kpi-card">
            <div className="kpi-label">Seguimiento</div>
            <div className="kpi">{(d.alerts.by_status.no_validada ?? 0) + (d.alerts.by_status.en_revision ?? 0)}</div>
            <div className="kpi-sub">Sin validar {d.alerts.by_status.no_validada ?? 0} · En revisión {d.alerts.by_status.en_revision ?? 0}</div>
          </div>
          <div className="card kpi-card">
            <div className="kpi-label">Registros de datos</div>
            <div className="kpi">{d.records.total}</div>
            <div className="meter" aria-hidden>
              <span style={{ width: pct(d.records.real, d.records.total), background: "var(--accent)" }} />
              <span style={{ width: pct(d.records.simulated, d.records.total), background: "var(--amber-500)" }} />
            </div>
            <div className="kpi-sub">Reales {d.records.real} · Simulados {d.records.simulated}</div>
          </div>
          <div className="card kpi-card">
            <div className="kpi-label">Módulos</div>
            <div className="kpi">{nMods}</div>
            <div className="meter" aria-hidden>
              {Object.keys(MOD_TXT).map((k) => <span key={k} style={{ width: pct(modCounts[k] ?? 0, nMods), background: MOD_COLOR[k] }} />)}
            </div>
            <div className="kpi-sub">{Object.keys(MOD_TXT).map((k) => `${MOD_TXT[k]} ${modCounts[k] ?? 0}`).join(" · ")}</div>
          </div>
        </div>
      )}

      <div className="home-main">
        <div className="card home-map">
          <div className="card-head">
            <h2>Mapa territorial</h2>
            <a href="#/mapa" className="link-accent">Abrir mapa completo →</a>
          </div>
          <Suspense fallback={<Loading what="mapa" />}>
            <TerritorialMap compact layers={layers.data ?? []} visible={visible} alerts={alertsGeo.data} />
          </Suspense>
          <p className="small muted" style={{ margin: "8px 4px 0" }}>
            {layers.data ? `${layers.data.length} capas de NEURODATA` : "Cargando capas…"} ·{" "}
            {alertsGeo.data ? `${alertsGeo.data.features.length} alertas georreferenciadas` : "…"}. Solo se dibujan datos registrados.
          </p>
        </div>

        <div className="home-side">
          <div className="card">
            <div className="card-head"><h2>Seguimiento de alertas</h2><a href="#/alertas" className="link-accent">Ver todas →</a></div>
            <ErrorText error={latest.error} />
            {latest.loading && !latest.data && <Loading what="alertas" />}
            {latest.data && latest.data.length === 0 && (
              <EmptyState title="Sin alertas registradas" icon="alert">Las alertas experimentales aparecerán aquí con su estado de validación.</EmptyState>
            )}
            {latest.data && latest.data.length > 0 && (
              <ul className="feed">{latest.data.map((a) => (
                <li key={a.id}>
                  <div className="feed-main">
                    <div className="feed-title">{a.title}</div>
                    <div className="feed-meta">{fmtDate(a.created_at)} · {STATUS_TXT[a.validation_status] ?? a.validation_status}
                      {a.is_simulated ? " · SIMULADA" : ""}</div>
                  </div>
                  <LevelBadge level={a.level} />
                </li>
              ))}</ul>
            )}
          </div>

          <div className="card">
            <h2>Actividad reciente</h2>
            {d && d.recent_activity.length === 0 && <p className="muted small">Sin actividad registrada.</p>}
            {d && d.recent_activity.length > 0 && (
              <ul className="feed">{d.recent_activity.slice(0, 6).map((a, i) => (
                <li key={i}>
                  <span className={`feed-dot${a.success ? "" : " fail"}`} />
                  <div className="feed-main">
                    <div className="feed-title">{a.action.replaceAll("_", " ")}{a.success ? "" : " (fallido)"}</div>
                    <div className="feed-meta">{fmtDate(a.at)}{a.target_type ? ` · ${a.target_type}` : ""}</div>
                  </div>
                </li>
              ))}</ul>
            )}
          </div>
        </div>
      </div>

      <div className="grid grid-3">
        <div className="card">
          <h2>Datos por tipo</h2>
          {d && byType.length === 0 && <p className="muted small">Aún no hay datos cargados en NEURODATA.</p>}
          <div className="bars">{byType.map(([t, n]) => (
            <div key={t} className="bar-row">
              <span>{t.replaceAll("_", " ")}</span><span className="muted">{n}</span>
              <div className="meter"><span style={{ width: `${(100 * n) / maxType}%`, background: "var(--teal-500)" }} /></div>
            </div>
          ))}</div>
        </div>
        <div className="card">
          <h2>Fuentes de datos</h2>
          {d && d.sources.length === 0 && <p className="muted small">Ninguna fuente registrada todavía.</p>}
          <ul className="feed">{d?.sources.slice(0, 5).map((s) => (
            <li key={s.name}><div className="feed-main"><div className="feed-title">{s.name}</div>
              <div className="feed-meta">{s.kind} · licencia: {s.license}</div></div></li>
          ))}</ul>
          {d && d.sources.length > 5 && <a href="#/neurodata" className="link-accent">+{d.sources.length - 5} fuentes más →</a>}
        </div>
        <div className="card">
          <h2>Accesos rápidos</h2>
          <div className="quick">{QUICK.map(([href, label]) => <a key={href} href={href}>{label}</a>)}</div>
          <p className="small muted" style={{ marginTop: 12, marginBottom: 0 }}>
            Las alertas y predicciones son experimentales: no sustituyen a INDECI, COEN ni a las autoridades competentes.
          </p>
        </div>
      </div>
    </div>
  );
}

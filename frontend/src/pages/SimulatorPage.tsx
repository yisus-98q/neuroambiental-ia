import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { EmptyState } from "../components/EmptyState";
import { Loading, Notice } from "../components/Notice";
import type { PickedPoint, SimMode } from "../maps/SimScene3D";
import { lightLimits, niceInterval, type GridMesh } from "../maps/simGeometry";
import { HYPSO_STOPS } from "../maps/terrainPalette";
import { api } from "../services/api";
import { useApi } from "../services/useApi";

const SimScene3D = lazy(() => import("../maps/SimScene3D"));

interface TerrainLite { id: string; title: string; bbox: number[]; extra: { grid?: { res: number; width: number; height: number } } }
interface MeshResp extends GridMesh { id: string; valid_pct?: number; attribution?: string }

const fmt = (v: number, d = 0) => v.toLocaleString("es-PE", { maximumFractionDigits: d, minimumFractionDigits: d });

/** NEURO 3D SIMULATOR (misión 2.2). Fase 2: escena híbrida sobre DEM real; el motor físico llega en la fase 5. */
export function SimulatorPage() {
  const terrains = useApi<TerrainLite[]>("/api/neuro3d/terrains");
  const light = typeof document !== "undefined" && document.documentElement.dataset.perf === "on";
  const limits = lightLimits(light);
  const [demId, setDemId] = useState("");
  const [mesh, setMesh] = useState<MeshResp | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [mode, setMode] = useState<SimMode>("voxel");
  const [exag, setExag] = useState(1.5);
  const [showContours, setShowContours] = useState(true);
  const [picked, setPicked] = useState<PickedPoint | null>(null);
  const meshSize = light ? 256 : 512;

  const list = terrains.data ?? [];
  useEffect(() => { if (!demId && list.length) setDemId(list[0].id); }, [list, demId]);
  useEffect(() => {
    if (!demId) return;
    setLoading(true); setError(null); setPicked(null);
    api<MeshResp>(`/api/neuro3d/terrains/${demId}/mesh?max_size=${meshSize}`)
      .then(setMesh).catch((e) => setError((e as Error).message)).finally(() => setLoading(false));
  }, [demId, meshSize]);

  const interval = useMemo(() => (mesh ? niceInterval(mesh.min, mesh.max) : 100), [mesh]);
  const dem = list.find((t) => t.id === demId);
  const cellVisual = mesh ? mesh.extent_m[0] / mesh.width : 0;
  const cellPhysical = dem?.extra.grid ? (mesh ? mesh.extent_m[0] / dem.extra.grid.width : 0) : 0;
  const pickedElev = picked && mesh ? mesh.heights[picked.row * mesh.width + picked.col] : null;

  return (
    <div className="stack">
      <div className="card">
        <div className="card-head">
          <div>
            <div className="small muted" style={{ letterSpacing: ".06em" }}>NEURO 3D SIMULATOR · NEURO ROCKFALL</div>
            <h1>Simulador territorial 3D</h1>
          </div>
          <span className="badge badge-sim">Fase 2 · escena híbrida</span>
        </div>
        <Notice kind="dev"><strong>Herramienta científica en construcción.</strong> Esta fase muestra el terreno REAL (DEM Copernicus) en modo vóxel y
          científico. El motor de caída de rocas aún no está activo: no se muestra ninguna trayectoria ni resultado. Con un DEM de ≈30 m,
          cualquier simulación futura será un ESCENARIO NO CALIBRADO (los estudios de caída de rocas usan 1–5 m).</Notice>
      </div>

      {terrains.loading && !terrains.data && <Loading what="terrenos" />}
      {terrains.data && list.length === 0 && (
        <EmptyState title="No hay terrenos descargados" icon="terrain">Descargue un DEM en NEURO 3D LAB (o con «descargar-dem» del CLI). El simulador no usa terrenos inventados.</EmptyState>
      )}

      {list.length > 0 && (
        <div style={{ display: "grid", gridTemplateColumns: "minmax(200px, 240px) minmax(0, 1fr) minmax(220px, 280px)", gap: 16 }} className="sim-grid">
          {/* Panel izquierdo: capas */}
          <aside className="card stack" aria-label="Capas">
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
            <div className="small muted">
              <strong>Pendientes (fases 3–4):</strong> geología, vegetación, viviendas, infraestructura y obstáculos (OpenStreetMap y ESA WorldCover autorizados; aún no descargados).
            </div>
          </aside>

          {/* Panel central: visor */}
          <section className="card" aria-label="Visor 3D">
            {loading && <Loading what="malla del terreno" />}
            {error && <p className="error">{error}</p>}
            {mesh && (
              <Suspense fallback={<Loading what="visor 3D" />}>
                <SimScene3D mesh={mesh} mode={mode} exaggeration={exag} showContours={showContours} contourInterval={interval}
                  maxVoxels={limits.maxVoxels} picked={picked} onPick={setPicked} />
              </Suspense>
            )}
            {mesh && (
              <div className="row small" style={{ justifyContent: "space-between", marginTop: 8 }}>
                <span className="row" style={{ gap: 6 }}>Altitud
                  <span aria-hidden style={{ width: 120, height: 10, borderRadius: 4, background: `linear-gradient(90deg, ${HYPSO_STOPS.map(([p, c]) => `${c} ${p * 100}%`).join(",")})` }} />
                  {fmt(mesh.min)}–{fmt(mesh.max)} m</span>
                <span>Extensión {fmt(mesh.extent_m[0] / 1000, 1)} × {fmt(mesh.extent_m[1] / 1000, 1)} km · celda visual ≈{fmt(cellVisual)} m</span>
              </div>
            )}
          </section>

          {/* Panel derecho: propiedades */}
          <aside className="card stack" aria-label="Propiedades">
            <h2>Propiedades</h2>
            {!picked ? <p className="small muted">Haga clic sobre el terreno para elegir un punto (futuro punto de inicio de la caída).</p> : (
              <table><tbody>
                <tr><th>Longitud</th><td>{fmt(picked.lon, 5)}</td></tr>
                <tr><th>Latitud</th><td>{fmt(picked.lat, 5)}</td></tr>
                <tr><th>Altitud (malla visual)</th><td>{pickedElev != null ? `${fmt(pickedElev)} m` : "—"}</td></tr>
              </tbody></table>
            )}
            <div className="small muted">
              <p style={{ margin: 0 }}><strong>Resolución:</strong> malla visual ≈{fmt(cellVisual)} m; DEM físico ≈{fmt(cellPhysical)} m
                {dem?.extra.grid ? ` (${dem.extra.grid.width}×${dem.extra.grid.height})` : ""}. El motor usará el DEM físico completo, no la malla visual.</p>
              <p style={{ margin: "6px 0 0" }}><strong>Procedencia:</strong> {mesh?.attribution ?? "Copernicus DEM GLO-30"}.</p>
              {light && <p style={{ margin: "6px 0 0" }}><strong>Modo ligero:</strong> ≤ {fmt(limits.maxVoxels)} columnas vóxel, malla de {meshSize} px, sin sombras. La precisión física no cambia.</p>}
            </div>
          </aside>
        </div>
      )}

      {/* Barra inferior: simulación (inactiva hasta la fase 5) */}
      <div className="card row" style={{ justifyContent: "space-between" }} aria-label="Control de simulación">
        <span className="small"><strong>Estado:</strong> motor ROCKFALL no disponible todavía (fase 5). Tiempo de simulación: —</span>
        <span className="row">
          <button className="btn btn-ghost" disabled data-tip="Disponible en la fase 5">Ejecutar</button>
          <button className="btn btn-ghost" disabled>Pausar</button>
          <button className="btn btn-ghost" disabled>Reiniciar</button>
          <button className="btn btn-ghost" disabled>Cancelar</button>
        </span>
      </div>
    </div>
  );
}

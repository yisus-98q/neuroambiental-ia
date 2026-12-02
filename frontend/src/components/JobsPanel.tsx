/* Trabajos del backend (Job Manager). La página solo consulta y pide acciones: cerrar o recargar no detiene nada. */
import { useEffect, useState } from "react";
import { api, canWrite, post, session } from "../services/api";

export type Job = {
  id: string; tipo: string; estado: string; progreso: number; detalle: string; error: string | null;
  resultado: Record<string, unknown> | null; pausable: boolean; reanudable: boolean; creado: string | null;
};
type Estado = { por_estado: Record<string, number>; en_cola: number; activos: Job[]; trabajador_activo: boolean };

const LABEL: Record<string, string> = {
  queued: "En cola", initializing: "Iniciando", running: "Ejecutando", paused: "Pausado", completed: "Completado",
  failed: "Error", cancelled: "Cancelado", interrupted: "Interrumpido", resumable: "Recuperable",
};
export const TERMINAL = ["completed", "failed", "cancelled", "interrupted"];

/** Consulta periódica; un fallo de red no borra lo último conocido (el trabajo sigue en el servidor). */
export function usePoll<T>(path: string | null, ms = 3000) {
  const [data, setData] = useState<T | null>(null);
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    const tick = () => api<T>(path).then((d) => { if (alive) { setData(d); setOffline(false); } })
      .catch(() => { if (alive) setOffline(true); });
    tick();
    const t = window.setInterval(() => { if (!document.hidden) tick(); }, ms);
    return () => { alive = false; window.clearInterval(t); };
  }, [path, ms]);
  return { data, offline };
}

export function JobsPanel({ compact = false }: { compact?: boolean }) {
  const { data: est, offline } = usePoll<Estado>("/api/jobs/estado");
  const { data: recent } = usePoll<Job[]>(compact ? null : "/api/jobs?limit=8", 4000);
  const [err, setErr] = useState<string | null>(null);
  const write = canWrite(session.user());
  const act = (id: string, accion: string) => post(`/api/jobs/${id}/accion`, { accion }).then(() => setErr(null))
    .catch((e: Error) => setErr(e.message));
  const list = compact ? est?.activos ?? [] : recent ?? [];
  // Estado real del cerebro y de la voz (solo en el inicio)
  const { data: prov } = usePoll<{ llm_local: { disponible: boolean; nota: string } }>(compact ? "/api/neurovoice/agent/provider" : null, 30000);
  const { data: tts } = usePoll<{ disponible: boolean; voz: string | null }>(compact ? "/api/neurovoice/tts/estado" : null, 30000);

  return (
    <section className="card stack" aria-label="Trabajos del backend">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Trabajos del backend</h2>
        <span className="small muted">
          {offline ? "Sin conexión: los trabajos siguen en el servidor" : est
            ? `${est.activos.length} en curso · ${est.en_cola} en cola · ${est.por_estado.failed ?? 0} con error`
            : "Consultando…"}
        </span>
      </div>
      {compact && (
        <div className="small muted" style={{ display: "grid", gap: 2 }}>
          <span>Backend: {offline ? "sin conexión" : est ? (est.trabajador_activo ? "trabajando" : "en espera") : "…"}</span>
          <span>Agente: {prov ? (prov.llm_local.disponible ? "modelo de lenguaje local activo" : "red local de intenciones (modo alternativo)") : "…"}</span>
          <span>Voz: {tts ? (tts.disponible ? `Piper · ${tts.voz}` : "voz del navegador (Piper no disponible)") : "…"}</span>
        </div>
      )}
      {list.length === 0 && <p className="small muted" style={{ margin: 0 }}>No hay trabajos {compact ? "en curso" : "registrados"}.</p>}
      {list.map((j) => (
        <div key={j.id} className="stack" style={{ gap: 4 }}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span><strong>{j.tipo}</strong> · {LABEL[j.estado] ?? j.estado}{j.detalle ? ` · ${j.detalle}` : ""}</span>
            {write && !TERMINAL.includes(j.estado) && (
              <span className="row" style={{ gap: 4 }}>
                {j.pausable && ["queued", "running"].includes(j.estado) && <button className="btn btn-ghost" onClick={() => act(j.id, "pausar")}>Pausar</button>}
                {["paused", "resumable"].includes(j.estado) && <button className="btn btn-ghost" onClick={() => act(j.id, "reanudar")}>Reanudar</button>}
                <button className="btn btn-ghost" onClick={() => act(j.id, "cancelar")}>Cancelar</button>
              </span>
            )}
          </div>
          {!TERMINAL.includes(j.estado) && (
            <div className="meter" role="progressbar" aria-valuenow={Math.round(j.progreso * 100)} aria-valuemin={0} aria-valuemax={100}>
              <span style={{ width: `${Math.round(j.progreso * 100)}%`, background: "var(--accent)" }} />
            </div>
          )}
          {j.error && <span className="small error">{j.error}</span>}
        </div>
      ))}
      {err && <p className="error" role="alert" style={{ margin: 0 }}>{err}</p>}
    </section>
  );
}

import { useState } from "react";
import { fmtDate, post } from "../services/api";
import { useApi } from "../services/useApi";
import { EmptyState } from "./EmptyState";
import { ErrorText, Loading, Notice } from "./Notice";

interface SyncLog { started_at: string; finished_at: string; ok: boolean; tables: Record<string, number>; error: string | null }
interface SupaStatus {
  configurado: boolean; config_valida: boolean; host: string; tipo_clave: string; problemas: string[];
  conectado: boolean; error: string | null; ultima_sincronizacion: SyncLog | null; tablas: string[]; buckets: string[];
}
interface SyncResult { ok: boolean; started_at: string; tables: Record<string, number>; total: number }

/** Estado de la réplica central en Supabase. La clave secreta nunca llega al navegador: todo pasa por el backend. */
export function SupabasePanel({ isAdmin }: { isAdmin: boolean }) {
  const st = useApi<SupaStatus>("/api/supabase/status");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<SyncResult | null>(null);

  async function sync() {
    setBusy(true); setError(null); setResult(null);
    try { setResult(await post<SyncResult>("/api/supabase/sync", {})); st.reload(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const s = st.data;
  const last = s?.ultima_sincronizacion;
  return (
    <div className="card stack">
      <div className="card-head">
        <h2>Supabase · réplica central</h2>
        {s && <span className={`badge ${s.conectado ? "badge-ok" : "badge-partial"}`}>{s.conectado ? "conectado" : s.configurado ? "sin conexión" : "no configurado"}</span>}
      </div>
      {st.loading && !s && <Loading what="estado de Supabase" />}
      <ErrorText error={st.error} />
      {s && !s.configurado && (
        <EmptyState title="Supabase no está configurado" icon="data">
          La plataforma funciona en local. Para activar la réplica, añada SUPABASE_URL y SUPABASE_SECRET_KEY al archivo .env
          del servidor y reinícielo.
        </EmptyState>
      )}
      {s && s.configurado && (
        <>
          <p className="small">Proyecto: <code>{s.host || "—"}</code> · Clave: {s.tipo_clave} · {s.tablas.length} tablas · {s.buckets.length} buckets privados</p>
          {s.problemas.length > 0 && <Notice kind="danger">{s.problemas.join(" ")}</Notice>}
          {s.error && <Notice kind="danger">{s.error}</Notice>}
          {s.conectado && !last && <p className="muted small">Todavía no se ha sincronizado nada.</p>}
          {last && (
            <p className="small">
              Última sincronización: <strong>{fmtDate(last.started_at)}</strong> · {last.ok ? "correcta" : "con error"} ·{" "}
              {Object.values(last.tables ?? {}).reduce((a, b) => a + b, 0)} filas
              {last.error && <><br /><span className="error">{last.error}</span></>}
            </p>
          )}
          {isAdmin ? (
            <div className="row">
              <button className="btn" onClick={sync} disabled={busy || !s.conectado}>{busy ? "Sincronizando…" : "Sincronizar ahora"}</button>
              <span className="small muted">Envía la base local (sin contraseñas ni conversaciones). No borra nada en Supabase.</span>
            </div>
          ) : <p className="small muted">Solo el administrador puede sincronizar.</p>}
          <ErrorText error={error} />
          {result && (
            <Notice kind="ok">
              {result.total} filas enviadas: {Object.entries(result.tables).filter(([, n]) => n > 0).map(([t, n]) => `${t} ${n}`).join(" · ") || "ninguna tabla con datos"}.
            </Notice>
          )}
        </>
      )}
    </div>
  );
}

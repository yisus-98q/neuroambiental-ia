import { useState } from "react";
import { fmtDate, post } from "../services/api";
import { loadResearch, setResearch, useResearch } from "../services/research";
import { useApi } from "../services/useApi";
import { ErrorText, Loading } from "./Notice";

interface Row { id: string; username: string; role_key: string; is_active: boolean; puede_activar: boolean; research_mode: boolean; actualizado: string | null }

/** Configuración del Modo Analítica e Investigación (propio y, para el administrador, de cada usuario). */
export function ResearchSettings({ isAdmin, myId }: { isAdmin: boolean; myId: string }) {
  const rs = useResearch();
  const users = useApi<Row[]>(isAdmin ? "/api/lab/settings/users" : null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function toggleMine(on: boolean) {
    setBusy(true); setError(null);
    try { await setResearch(on); users.reload(); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function toggleUser(u: Row, on: boolean) {
    setError(null);
    try {
      await post(`/api/lab/settings/users/${u.id}`, { research_mode: on });
      users.reload();
      if (u.id === myId) await loadResearch(true);
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="card stack">
      <div className="card-head">
        <h2>Modo Analítica e Investigación</h2>
        <span className={`badge ${rs.research_mode ? "badge-ok" : "badge-dev"}`}>{rs.research_mode ? "activo" : "inactivo"}</span>
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Muestra NEURO LAB y los módulos especializados para personal autorizado (analistas e investigadores).
        No concede permisos: el servidor verifica el rol en cada operación. Desactivarlo no detiene trabajos ni borra datos.
      </p>
      {!rs.loaded ? <Loading what="estado" /> : rs.puede_activar ? (
        <label className="switch">
          <input type="checkbox" checked={rs.research_mode} disabled={busy} onChange={(e) => toggleMine(e.target.checked)} />
          {rs.research_mode ? "Activado para mi cuenta" : "Desactivado para mi cuenta"}
        </label>
      ) : <p className="small">Su rol (lector) no permite activarlo. Solicite acceso al administrador.</p>}
      <ErrorText error={error ?? rs.error} />

      {isAdmin && (
        <div>
          <h3 style={{ marginTop: 8 }}>Administración por usuario</h3>
          {users.loading && !users.data && <Loading what="usuarios" />}
          {users.data && (
            <div className="table-wrap"><table>
              <thead><tr><th>Usuario</th><th>Rol</th><th>Modo</th><th>Último cambio</th></tr></thead>
              <tbody>{users.data.map((u) => (
                <tr key={u.id}>
                  <td>{u.username}{u.is_active ? "" : " (inactivo)"}</td><td>{u.role_key}</td>
                  <td>{u.puede_activar
                    ? <label className="switch"><input type="checkbox" checked={u.research_mode} onChange={(e) => toggleUser(u, e.target.checked)} aria-label={`Modo de ${u.username}`} /></label>
                    : <span className="small muted">no disponible para su rol</span>}</td>
                  <td className="small">{u.actualizado ? fmtDate(u.actualizado) : "—"}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </div>
      )}
    </div>
  );
}

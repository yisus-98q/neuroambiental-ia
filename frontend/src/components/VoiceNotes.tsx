import { useState, type FormEvent } from "react";
import { fmtDate, post } from "../services/api";
import { useApi } from "../services/useApi";
import { EmptyState } from "./EmptyState";
import { ErrorText, Loading } from "./Notice";

interface Note {
  id: string; created_at: string; title: string; body: string; language: string;
  transcript: string | null; transcript_consent: boolean; linked_type: string | null; linked_id: string | null;
}
const LINKS: [string, string][] = [["", "Sin vínculo"], ["data_record", "Registro de datos"], ["event", "Evento"],
  ["alert", "Alerta"], ["run", "Ejecución"], ["experiment", "Experimento"], ["scenario", "Escenario"], ["report", "Informe"]];
const EMPTY = { title: "", body: "", transcript: "", consent: false, linked_type: "", linked_id: "" };

/** Voice Notes: notas propias, con transcripción solo si el usuario da su consentimiento explícito. */
export function VoiceNotes({ dictation }: { dictation?: string }) {
  const notes = useApi<Note[]>("/api/voice-notes?limit=50");
  const [f, setF] = useState(EMPTY);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null); setSaving(true);
    try {
      await post("/api/voice-notes", {
        title: f.title, body: f.body,
        transcript: f.consent && f.transcript.trim() ? f.transcript : null, transcript_consent: f.consent,
        linked_type: f.linked_type || null, linked_id: f.linked_type ? f.linked_id.trim() : null,
      });
      setF(EMPTY); notes.reload();
    } catch (err) { setError((err as Error).message); }
    finally { setSaving(false); }
  }

  return (
    <div className="grid grid-2">
      <form className="card stack" onSubmit={save}>
        <h2>Nueva Voice Note</h2>
        <div className="field"><label htmlFor="vn-t">Título</label><input id="vn-t" maxLength={160} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></div>
        <div className="field"><label htmlFor="vn-b">Nota</label><textarea id="vn-b" rows={4} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></div>
        <div className="field">
          <label htmlFor="vn-tr">Transcripción {dictation && <button type="button" className="btn" style={{ marginLeft: 8 }} onClick={() => setF({ ...f, transcript: dictation })}>Usar último dictado</button>}</label>
          <textarea id="vn-tr" rows={3} value={f.transcript} onChange={(e) => setF({ ...f, transcript: e.target.value })} disabled={!f.consent} placeholder={f.consent ? "" : "Active el consentimiento para guardar una transcripción"} />
        </div>
        <label className="small"><input type="checkbox" checked={f.consent} onChange={(e) => setF({ ...f, consent: e.target.checked })} /> Autorizo guardar la transcripción de esta nota</label>
        <div className="grid grid-2">
          <div className="field"><label htmlFor="vn-lt">Vincular a</label><select id="vn-lt" value={f.linked_type} onChange={(e) => setF({ ...f, linked_type: e.target.value })}>
            {LINKS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></div>
          <div className="field"><label htmlFor="vn-li">Id (32 hex)</label><input id="vn-li" value={f.linked_id} disabled={!f.linked_type} pattern="[0-9a-f]{32}" required={!!f.linked_type} onChange={(e) => setF({ ...f, linked_id: e.target.value })} /></div>
        </div>
        <div><button className="btn" disabled={saving}>{saving ? "Guardando…" : "Guardar nota"}</button></div>
        <ErrorText error={error} />
      </form>
      <div className="card">
        <h2>Mis notas</h2>
        {notes.loading && !notes.data && <Loading what="notas" />}
        <ErrorText error={notes.error} />
        {notes.data && notes.data.length === 0 && <EmptyState title="Sin notas todavía" icon="mic">Las notas que guarde aparecerán aquí.</EmptyState>}
        {notes.data && notes.data.length > 0 && (
          <div className="stack">{notes.data.map((n) => (
            <div key={n.id} className="small">
              <strong>{n.title || "(sin título)"}</strong> · <span className="muted">{fmtDate(n.created_at)}</span>
              {n.linked_type && <span className="muted"> · {n.linked_type} {n.linked_id?.slice(0, 8)}…</span>}
              {n.body && <p style={{ margin: "4px 0" }}>{n.body}</p>}
              {n.transcript && <p className="muted" style={{ margin: "4px 0" }}>Transcripción: {n.transcript}</p>}
            </div>
          ))}</div>
        )}
      </div>
    </div>
  );
}

/* Prueba comparativa de voz: la voz DEFINITIVA se elige al final, tras comprobar que todo el sistema funciona.
   Aquí se mide lo medible con una frase fija (latencia hasta que suena y duración) y se deja una columna para la valoración
   humana de la calidad (1–5): la calidad no se mide con un cronómetro. Nada sale del navegador: solo proveedores locales. */
import { useEffect, useRef, useState } from "react";
import { TEST_SENTENCE, voice, type TtsHandle, type TtsProvider, type VoiceInfo } from "./index";

interface Row { n: number; proveedor: string; voz: string; tipo: string; latencia: number | null; duracion: number | null; nota: number | null }

export function VoiceCompare({ lang = "es-PE" }: { lang?: string }) {
  const [rows, setRows] = useState<Row[]>([]);
  const [playing, setPlaying] = useState<string | null>(null);
  const [rate, setRate] = useState(1);
  const [tick, setTick] = useState(0);
  const handle = useRef<TtsHandle | null>(null);
  const seq = useRef(0);

  useEffect(() => {   // las voces del sistema se cargan de forma asíncrona
    const s = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    if (!s) return;
    const on = () => setTick((t) => t + 1);
    s.addEventListener?.("voiceschanged", on);
    return () => { s.removeEventListener?.("voiceschanged", on); handle.current?.cancel(); };
  }, []);

  function test(p: TtsProvider, v: VoiceInfo) {
    handle.current?.cancel();
    const key = `${p.id}:${v.id}`, t0 = performance.now();
    let t1: number | null = null;
    setPlaying(key);
    const finish = (dur: number | null) => {
      setPlaying((k) => (k === key ? null : k));
      setRows((r) => [...r, { n: ++seq.current, proveedor: p.label, voz: `${v.name} (${v.lang})`, tipo: v.local ? "local" : "remota", latencia: t1 === null ? null : Math.round(t1 - t0), duracion: dur, nota: null }]);
    };
    try {
      handle.current = p.speak(TEST_SENTENCE, { lang: v.lang, volume: 0.9, rate, voiceId: v.id }, {
        onStart: () => { t1 = performance.now(); },
        onEnd: () => finish(t1 === null ? null : Math.round(performance.now() - t1)),
      });
    } catch { setPlaying(null); }
  }

  const providers = voice.listTts();
  const stt = voice.listStt();
  void tick;
  return (
    <div className="card stack">
      <h2>Prueba comparativa de voz</h2>
      <p className="small muted" style={{ margin: 0 }}>Preparación para la elección final: <strong>la voz definitiva se decide después de comprobar todo el sistema</strong>.
        Aquí se mide, con la misma frase, la latencia hasta que suena y la duración; la calidad la valora usted (1–5). Solo se ofrecen proveedores que
        funcionan en este equipo; las alternativas locales no instaladas (Vosk, Whisper, Piper) están evaluadas en <code>docs/VOZ_EVALUACION_PROVEEDORES.md</code>.</p>
      <div className="table-wrap"><table>
        <thead><tr><th>Etapa</th><th>Proveedor</th><th>Tipo</th><th>Disponible</th><th>¿A dónde va su voz o su texto?</th></tr></thead>
        <tbody>
          {stt.map((p) => <tr key={p.id}><td>Reconocimiento (STT)</td><td>{p.label}</td><td>{p.kind}</td><td>{p.available() ? "sí" : "no"}</td><td className="small">{p.privacy}</td></tr>)}
          {providers.map((p) => <tr key={p.id}><td>Síntesis (TTS)</td><td>{p.label}</td><td>{p.kind}</td><td>{p.available() ? "sí" : "no"}</td><td className="small">{p.privacy}</td></tr>)}
        </tbody></table></div>
      <label className="small" htmlFor="vc-rate">Ritmo de lectura: {rate.toFixed(1)}×
        <input id="vc-rate" type="range" min={0.7} max={1.4} step={0.1} value={rate} onChange={(e) => setRate(Number(e.target.value))} style={{ marginLeft: 8, width: 140 }} /></label>
      {providers.filter((p) => p.available()).map((p) => {
        const vs = p.voices(lang);
        return (
          <div key={p.id} className="stack" style={{ gap: 6 }}>
            <strong className="small">{p.label} · {vs.length} voz(ces) en español</strong>
            {vs.length === 0 && <p className="small muted" style={{ margin: 0 }}>No hay voces en español instaladas en este equipo para este proveedor.</p>}
            <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
              {vs.map((v) => (
                <button key={v.id} className={playing === `${p.id}:${v.id}` ? "btn" : "btn btn-ghost"} onClick={() => (playing === `${p.id}:${v.id}` ? (handle.current?.cancel()) : test(p, v))}
                  title={`${v.lang} · ${v.local ? "voz local" : "voz remota: el texto sale del equipo"}`}>
                  {playing === `${p.id}:${v.id}` ? "■ " : "▶ "}{v.name}{v.local ? "" : " ☁"}</button>))}
            </div>
          </div>);
      })}
      {rows.length > 0 && (
        <div className="table-wrap"><table>
          <thead><tr><th>#</th><th>Voz</th><th>Tipo</th><th>Latencia (ms)</th><th>Duración (ms)</th><th>Calidad (1–5)</th></tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.n}><td>{r.n}</td><td>{r.voz}<div className="small muted">{r.proveedor}</div></td><td>{r.tipo}</td><td>{r.latencia ?? "—"}</td><td>{r.duracion ?? "—"}</td>
              <td><select aria-label={`Calidad de la voz ${r.voz}`} value={r.nota ?? ""} onChange={(e) => setRows((all) => all.map((x) => (x.n === r.n ? { ...x, nota: e.target.value ? Number(e.target.value) : null } : x)))}>
                <option value="">—</option>{[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}</select></td></tr>))}</tbody></table></div>
      )}
      <p className="small muted" style={{ margin: 0 }}>La latencia depende de este equipo y de lo que esté ejecutando; repita varias veces antes de comparar. Los resultados no se guardan.</p>
    </div>
  );
}

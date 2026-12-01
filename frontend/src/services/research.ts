/** Estado del Modo Analítica e Investigación, compartido por toda la interfaz.
 *  La fuente de verdad es el servidor (/api/lab/settings): el navegador solo refleja lo que el servidor permite. */
import { useEffect, useSyncExternalStore } from "react";
import { api, post } from "./api";

export interface ResearchState { research_mode: boolean; puede_activar: boolean; loaded: boolean; error: string | null }

let state: ResearchState = { research_mode: false, puede_activar: false, loaded: false, error: null };
const listeners = new Set<() => void>();
const emit = (next: Partial<ResearchState>) => { state = { ...state, ...next }; listeners.forEach((l) => l()); };
let inflight: Promise<void> | null = null;

export function loadResearch(force = false): Promise<void> {
  if (inflight && !force) return inflight;
  inflight = api<{ research_mode: boolean; puede_activar: boolean }>("/api/lab/settings")
    .then((d) => emit({ ...d, loaded: true, error: null }))
    .catch((e: Error) => emit({ loaded: true, error: e.message }));
  return inflight;
}

export async function setResearch(on: boolean): Promise<void> {
  try {
    const d = await post<{ research_mode: boolean; puede_activar: boolean }>("/api/lab/settings", { research_mode: on });
    emit({ ...d, error: null });
  } catch (e) {
    emit({ error: (e as Error).message });
    throw e;
  }
}

export function useResearch(): ResearchState {
  const snap = useSyncExternalStore((cb) => { listeners.add(cb); return () => listeners.delete(cb); }, () => state);
  useEffect(() => { if (!state.loaded) void loadResearch(); }, []);
  return snap;
}

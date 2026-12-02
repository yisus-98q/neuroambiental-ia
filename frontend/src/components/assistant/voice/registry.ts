/* Registro de proveedores de voz (puro: sin importar los proveedores, para probarlo en Node). La elección se recuerda
   como comodidad del usuario en este navegador; si el almacenamiento no está disponible o el proveedor ya no existe,
   se usa el primero disponible. Añadir un proveedor = pasarlo a createVoiceRegistry (ver index.ts). */
import type { SttProvider, TtsProvider } from "./types";

export interface KeyValueStore { getItem(k: string): string | null; setItem(k: string, v: string): void }
const KEY = { stt: "neurovoice_stt", tts: "neurovoice_tts" } as const;

export function createVoiceRegistry(stt: SttProvider[], tts: TtsProvider[], store: () => KeyValueStore | null) {
  const read = (k: string): string | null => { try { return store()?.getItem(k) ?? null; } catch { return null; } };
  const write = (k: string, v: string) => { try { store()?.setItem(k, v); } catch { /* opcional */ } };
  function pick<T extends { id: string; available(): boolean }>(list: T[], key: string): T {
    const saved = read(key);
    return list.find((p) => p.id === saved && p.available()) ?? list.find((p) => p.available()) ?? list[0];
  }
  return {
    listStt: () => stt, listTts: () => tts,
    getStt: () => pick(stt, KEY.stt), getTts: () => pick(tts, KEY.tts),
    selectStt(id: string): boolean { if (!stt.some((p) => p.id === id)) return false; write(KEY.stt, id); return true; },
    selectTts(id: string): boolean { if (!tts.some((p) => p.id === id)) return false; write(KEY.tts, id); return true; },
  };
}

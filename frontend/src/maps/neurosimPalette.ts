/** Paleta propia del mundo de bloques NEUROSIM (sin texturas ni recursos de ningún juego).
 *  Sin dependencias de three.js: la leyenda de la página la importa sin cargar el visor 3D. */

/** Color base por clave de material (backend: modules/neurosim/materials.py). */
export const MATERIAL_COLORS: Record<string, string> = {
  roca: "#7d7a74",
  tierra: "#8a6a45",
  arena: "#d6c28a",
  arcilla: "#a8643e",
  cauce: "#5e6b66",
  construccion: "#bdb7a8",
};
/** La vegetación tiñe el bloque hacia este verde en proporción a su cobertura (0–1). */
export const VEG_COLOR = "#4f8f4a";
export const UNKNOWN_COLOR = "#9e9e9e";

/** Agua por profundidad (m): de lámina somera a profunda. Clases para la leyenda y el visor. */
export const WATER_CLASSES: { max: number; color: string; label: string }[] = [
  { max: 0.1, color: "#9fd8d2", label: "< 10 cm" },
  { max: 0.5, color: "#5fb3b0", label: "10–50 cm" },
  { max: 1.5, color: "#2f8a93", label: "0,5–1,5 m" },
  { max: Infinity, color: "#1c5f6e", label: "> 1,5 m" },
];
/** Por debajo de esta profundidad (m) la celda no se dibuja como agua (sigue contando en las métricas). */
export const WATER_MIN_DRAW_M = 0.01;

/** Flujo de detritos (huayco / aluvión con barro) por espesor (m). */
export const DEBRIS_CLASSES: { max: number; color: string; label: string }[] = [
  { max: 0.3, color: "#c9a77c", label: "< 30 cm" },
  { max: 1, color: "#a57a4c", label: "0,3–1 m" },
  { max: 3, color: "#7d5532", label: "1–3 m" },
  { max: Infinity, color: "#55381f", label: "> 3 m" },
];

/** Factor de seguridad (talud infinito). Índices de clase usados por el visor: 0, 1, 2; 255 = no aplica. */
export const FS_CLASSES: { max: number; color: string; label: string }[] = [
  { max: 1, color: "#c84040", label: "FS < 1 (inestable en el modelo)" },
  { max: 1.3, color: "#e9a23b", label: "FS 1–1,3 (margen bajo)" },
  { max: 9.99, color: "#7fb77e", label: "FS ≥ 1,3" },
];
export const FS_NONE = 255;

export function fsClass(fs: number): number {
  const i = FS_CLASSES.findIndex((c) => fs < c.max);
  return i < 0 ? FS_NONE : i;
}

/** Daño potencial ILUSTRATIVO de viviendas (niveles 0–3 del backend: housing.LEVELS). */
export const DAMAGE_COLORS = ["#eeeeea", "#e9c46a", "#f4a261", "#c84040"];
export const ROUTE_COLORS = { ok: "#3fa66b", no: "#e76f51" };
export const SAFE_COLOR = "#8fe0b0";

export type Fluid = "agua" | "detritos";

export function fluidClasses(f: Fluid) { return f === "agua" ? WATER_CLASSES : DEBRIS_CLASSES; }

export function waterColor(h: number, fluid: Fluid = "agua"): string {
  const cls = fluidClasses(fluid);
  return (cls.find((c) => h < c.max) ?? cls[cls.length - 1]).color;
}

export function hexToRgb01(hex: string): [number, number, number] {
  const v = parseInt(hex.slice(1), 16);
  return [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
}

/** Nivel de detalle del visor: lado del bloque en celdas (2 = bloques de 2×2 en dominios grandes o modo rendimiento). */
export function lodStride(n: number, perf: boolean): number {
  return n > 256 || (perf && n >= 128) ? 2 : 1;
}

/** Decodifica un fotograma uint16 little-endian en base64 (formato de /api/neurosim/lluvia). */
export function decodeU16(b64: string): Uint16Array {
  const bin = atob(b64);
  const out = new Uint16Array(bin.length >> 1);
  for (let k = 0; k < out.length; k++) out[k] = bin.charCodeAt(2 * k) | (bin.charCodeAt(2 * k + 1) << 8);
  return out;
}

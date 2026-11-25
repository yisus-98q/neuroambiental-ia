/* Geometría pura de NEURO 3D SIMULATOR (sin Three.js ni React): se prueba con `node --test`.
   La representación VOXEL y la CIENTÍFICA usan EXACTAMENTE las mismas coordenadas físicas (extent_m, bbox);
   el vóxel solo cuantiza la ALTURA visual y agrupa celdas: nunca altera el DEM que usa el motor físico. */

export interface GridMesh {
  width: number;
  height: number;
  bbox: number[];             // [minLon, minLat, maxLon, maxLat]
  min: number;
  max: number;
  heights: number[];          // m, fila a fila (norte → sur)
  extent_m: [number, number]; // ancho y alto reales (m)
  valid?: number[];
}

export const SCENE_SIZE = 100;   // unidades de escena del lado mayor

/** Escala horizontal (unidades de escena por metro). */
export function sceneScale(mesh: GridMesh): number {
  return SCENE_SIZE / Math.max(mesh.extent_m[0], mesh.extent_m[1]);
}

/** Celda (columna, fila) → posición de escena (x, z) del centro del vértice. */
export function cellToScene(mesh: GridMesh, col: number, row: number): [number, number] {
  const k = sceneScale(mesh);
  const x = (col / Math.max(1, mesh.width - 1) - 0.5) * mesh.extent_m[0] * k;
  const z = (row / Math.max(1, mesh.height - 1) - 0.5) * mesh.extent_m[1] * k;
  return [x, z];
}

/** Posición de escena (x, z) → coordenadas geográficas y celda más próxima. */
export function sceneToLonLat(mesh: GridMesh, x: number, z: number): { lon: number; lat: number; col: number; row: number } {
  const k = sceneScale(mesh);
  const fx = x / (mesh.extent_m[0] * k) + 0.5;
  const fz = z / (mesh.extent_m[1] * k) + 0.5;
  const [minx, miny, maxx, maxy] = mesh.bbox;
  const col = Math.min(mesh.width - 1, Math.max(0, Math.round(fx * (mesh.width - 1))));
  const row = Math.min(mesh.height - 1, Math.max(0, Math.round(fz * (mesh.height - 1))));
  return { lon: minx + fx * (maxx - minx), lat: maxy - fz * (maxy - miny), col, row };
}

/** Coordenadas geográficas → posición de escena (x, z). Inversa de sceneToLonLat. */
export function lonLatToScene(mesh: GridMesh, lon: number, lat: number): [number, number] {
  const k = sceneScale(mesh);
  const [minx, miny, maxx, maxy] = mesh.bbox;
  return [((lon - minx) / (maxx - minx) - 0.5) * mesh.extent_m[0] * k,
    ((maxy - lat) / (maxy - miny) - 0.5) * mesh.extent_m[1] * k];
}

export interface Voxels {
  step: number;           // celdas del DEM por vóxel (lado)
  cols: number;
  rows: number;
  size_m: [number, number]; // tamaño horizontal real de un vóxel (m)
  layer_m: number;          // grosor vertical de una capa de bloques (m)
  count: number;
  x: Float32Array;          // centro de escena
  z: Float32Array;
  top: Float32Array;        // altura (m) cuantizada a capas de layer_m — SOLO visual
  height: Float32Array;     // altura real media de las celdas agrupadas (m), para inspección
}

/** Agrupa el DEM en columnas de bloques: como máximo `maxInstances` columnas (modo ligero/potente). */
export function voxelize(mesh: GridMesh, maxInstances: number, layer_m = 0): Voxels {
  let step = 1;
  while (Math.ceil(mesh.width / step) * Math.ceil(mesh.height / step) > maxInstances) step++;
  const cols = Math.ceil(mesh.width / step), rows = Math.ceil(mesh.height / step);
  const size_m: [number, number] = [mesh.extent_m[0] / mesh.width * step, mesh.extent_m[1] / mesh.height * step];
  // Capa vertical: cúbica si el relieve lo permite, pero con al menos 64 niveles (solo afecta a la apariencia).
  const lm = layer_m > 0 ? layer_m
    : Math.max(1, Math.floor(Math.min(size_m[0], size_m[1], (mesh.max - mesh.min) / 64)));
  const n = cols * rows;
  const x = new Float32Array(n), z = new Float32Array(n), top = new Float32Array(n), hh = new Float32Array(n);
  let count = 0;
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      let sum = 0, cnt = 0;
      for (let rr = r * step; rr < Math.min(mesh.height, (r + 1) * step); rr++) {
        for (let cc = c * step; cc < Math.min(mesh.width, (c + 1) * step); cc++) {
          const i = rr * mesh.width + cc;
          if (mesh.valid && !mesh.valid[i]) continue;
          sum += mesh.heights[i]; cnt++;
        }
      }
      if (!cnt) continue;                     // sin dato: no se dibuja ningún bloque (no se inventa terreno)
      const mean = sum / cnt;
      const cc = Math.min(mesh.width - 1, c * step + (step - 1) / 2);
      const rr = Math.min(mesh.height - 1, r * step + (step - 1) / 2);
      const [sx, sz] = cellToScene(mesh, cc, rr);
      x[count] = sx; z[count] = sz; hh[count] = mean;
      top[count] = mesh.min + Math.round((mean - mesh.min) / lm) * lm;
      count++;
    }
  }
  return { step, cols, rows, size_m, layer_m: lm, count, x: x.subarray(0, count), z: z.subarray(0, count),
    top: top.subarray(0, count), height: hh.subarray(0, count) };
}

/** Curvas de nivel por «marching squares»: segmentos [c1, r1, c2, r2] en coordenadas de celda. */
export function contours(mesh: GridMesh, interval: number): Map<number, number[]> {
  const out = new Map<number, number[]>();
  if (interval <= 0) return out;
  const W = mesh.width, H = mesh.height, h = mesh.heights;
  const first = Math.ceil(mesh.min / interval) * interval;
  for (let level = first; level <= mesh.max; level += interval) {
    const seg: number[] = [];
    for (let r = 0; r < H - 1; r++) {
      for (let c = 0; c < W - 1; c++) {
        const i = r * W + c;
        if (mesh.valid && !(mesh.valid[i] && mesh.valid[i + 1] && mesh.valid[i + W] && mesh.valid[i + W + 1])) continue;
        const v = [h[i], h[i + 1], h[i + W + 1], h[i + W]];         // esquinas: NO, NE, SE, SO
        const pts: number[] = [];
        const edges: [number, number, number, number, number, number][] = [
          [0, 1, c, r, c + 1, r], [1, 2, c + 1, r, c + 1, r + 1], [2, 3, c + 1, r + 1, c, r + 1], [3, 0, c, r + 1, c, r]];
        for (const [a, b, ca, ra, cb, rb] of edges) {
          const va = v[a], vb = v[b];
          if ((va < level) !== (vb < level)) {
            const t = (level - va) / (vb - va);
            pts.push(ca + t * (cb - ca), ra + t * (rb - ra));
          }
        }
        if (pts.length === 4) seg.push(...pts);
        else if (pts.length === 8) seg.push(...pts);          // silla: dos segmentos
      }
    }
    if (seg.length) out.set(level, seg);
  }
  return out;
}

/** Intervalo de curvas «redondo» para unas 15 curvas en el rango de alturas. */
export function niceInterval(min: number, max: number, target = 15): number {
  const raw = Math.max(1, (max - min) / target);
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= raw) return m * p;
  return 10 * p;
}

/** Límites de instancias y trayectorias según el modo de rendimiento (no cambia la física). */
export function lightLimits(light: boolean) {
  return light
    ? { maxVoxels: 65_536, maxTrajectories: 50, shadows: false }
    : { maxVoxels: 262_144, maxTrajectories: 500, shadows: true };
}

/* ---------------------------------------------------------------- Fases 6–7: resultados del motor */

/** Paleta secuencial perceptualmente uniforme (aprox. viridis), legible con daltonismo. */
export const SEQ_STOPS: [number, string][] = [[0, "#440154"], [0.25, "#3b528b"], [0.5, "#21918c"], [0.75, "#5ec962"], [1, "#fde725"]];

function hex(c: string): [number, number, number] {
  return [parseInt(c.slice(1, 3), 16) / 255, parseInt(c.slice(3, 5), 16) / 255, parseInt(c.slice(5, 7), 16) / 255];
}

/** Color (rgb 0–1) de la paleta secuencial para una fracción 0–1 (se recorta). */
export function seqColor(f: number): [number, number, number] {
  const x = Math.min(1, Math.max(0, Number.isFinite(f) ? f : 0));
  for (let i = 1; i < SEQ_STOPS.length; i++) {
    const [p1, c1] = SEQ_STOPS[i];
    if (x <= p1) {
      const [p0, c0] = SEQ_STOPS[i - 1];
      const t = (x - p0) / (p1 - p0), a = hex(c0), b = hex(c1);
      return [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), a[2] + t * (b[2] - a[2])];
    }
  }
  return hex(SEQ_STOPS[SEQ_STOPS.length - 1][1]);
}

/** Altura de escena de una elevación real (m): la MISMA en los modos vóxel y científico. */
export function sceneY(mesh: GridMesh, z: number, exaggeration: number): number {
  return (z - mesh.min) * sceneScale(mesh) * exaggeration;
}

/** Punto de trayectoria del motor: [lon, lat, z (m), t (s), v (m/s), E (kJ)]. */
export type TrajPoint = [number, number, number, number, number, number];

/** Posición interpolada en el instante t (búsqueda binaria). Antes del inicio: primer punto; después: último. */
export function positionAt(points: TrajPoint[], t: number): TrajPoint | null {
  if (!points.length) return null;
  if (t <= points[0][3]) return points[0];
  const last = points[points.length - 1];
  if (t >= last[3]) return last;
  let lo = 0, hi = points.length - 1;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (points[mid][3] <= t) lo = mid; else hi = mid;
  }
  const a = points[lo], b = points[hi], f = (t - a[3]) / (b[3] - a[3] || 1);
  return a.map((v, i) => v + f * (b[i] - v)) as TrajPoint;
}

/** Marcas de leyenda «redondas» entre min y max. */
export function legendTicks(min: number, max: number, n = 4): number[] {
  if (!(max > min)) return [min];
  const step = niceInterval(min, max, n);
  const out: number[] = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(Number(v.toFixed(6)));
  return out;
}

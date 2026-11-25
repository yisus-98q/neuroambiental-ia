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

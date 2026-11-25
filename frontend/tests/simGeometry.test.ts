// Pruebas de geometría de NEURO 3D SIMULATOR con el ejecutor nativo de Node (node --test), sin dependencias.
import assert from "node:assert/strict";
import test from "node:test";
import { cellToScene, contours, type GridMesh, legendTicks, lightLimits, lonLatToScene, niceInterval, positionAt, sceneScale, sceneToLonLat, sceneY, seqColor, type TrajPoint, voxelize } from "../src/maps/simGeometry.ts";

function mesh(w: number, h: number, f: (c: number, r: number) => number, valid?: number[]) {
  const heights: number[] = [];
  for (let r = 0; r < h; r++) for (let c = 0; c < w; c++) heights.push(f(c, r));
  return { width: w, height: h, bbox: [-77.5, -9.5, -77.4, -9.4], min: Math.min(...heights), max: Math.max(...heights),
    heights, extent_m: [11000, 11000] as [number, number], valid };
}

test("coordenadas: escena ↔ lon/lat son inversas y los extremos caen en el bbox", () => {
  const m = mesh(50, 50, () => 3000);
  const [x, z] = lonLatToScene(m, -77.45, -9.45);
  const back = sceneToLonLat(m, x, z);
  assert.ok(Math.abs(back.lon + 77.45) < 1e-9 && Math.abs(back.lat + 9.45) < 1e-9);
  const nw = sceneToLonLat(m, ...cellToScene(m, 0, 0));
  assert.ok(Math.abs(nw.lon + 77.5) < 1e-9 && Math.abs(nw.lat + 9.4) < 1e-9);   // fila 0 = norte
});

test("vóxel: respeta el máximo de instancias, conserva la extensión y no inventa terreno sin dato", () => {
  const m = mesh(300, 300, (c) => 3000 + c);
  const v = voxelize(m, 10_000);
  assert.ok(v.count <= 10_000 && v.step === 3);
  assert.ok(Math.abs(v.size_m[0] * v.cols - 11000 * v.cols * v.step / 300) < 1e-6);
  const valid = Array(16).fill(1); valid[0] = 0;
  const small = mesh(4, 4, () => 3500, valid);
  assert.equal(voxelize(small, 100).count, 15);                    // la celda sin dato no genera bloque
});

test("vóxel: la altura cuantizada es solo visual y conserva la altura real para inspección", () => {
  const m = mesh(10, 10, (c, r) => 3000 + c * 7 + r * 3);
  const v = voxelize(m, 100, 5);
  for (let i = 0; i < v.count; i++) {
    assert.ok(Math.abs(v.top[i] - v.height[i]) <= 2.5 + 1e-6);    // como mucho media capa de diferencia
    assert.equal((v.top[i] - m.min) % 5, 0);
  }
});

test("vóxel: al menos 64 niveles verticales aunque el bloque sea grande", () => {
  const m = mesh(40, 40, (c) => 2500 + c * 90);                   // 2500–6010 m
  const v = voxelize(m, 100);                                      // bloques de ~2,75 km
  assert.ok((m.max - m.min) / v.layer_m >= 64 - 1e-9);
});

test("curvas de nivel: una rampa produce líneas rectas en la posición correcta", () => {
  const m = mesh(11, 11, (c) => 100 + c * 10);                    // 100…200 m de oeste a este
  const cs = contours(m, 50);
  assert.deepEqual([...cs.keys()], [100, 150, 200].filter((l) => cs.has(l)));
  const seg = cs.get(150)!;
  for (let i = 0; i < seg.length; i += 2) assert.ok(Math.abs(seg[i] - 5) < 1e-9);   // x = 5 celdas
});

test("intervalo de curvas y límites del modo ligero", () => {
  assert.equal(niceInterval(2000, 5000), 200);   // 3000 m / 15 = 200 m, ya «redondo»
  assert.equal(niceInterval(2000, 5600), 250);   // 240 m → 250 m
  const l = lightLimits(true), p = lightLimits(false);
  assert.ok(l.maxVoxels < p.maxVoxels && l.maxTrajectories < p.maxTrajectories && !l.shadows);
});

test("paleta secuencial: extremos, recorte y valores no finitos", () => {
  const a = seqColor(0), b = seqColor(1);
  assert.deepEqual(a.map((v) => Math.round(v * 255)), [0x44, 0x01, 0x54]);
  assert.deepEqual(b.map((v) => Math.round(v * 255)), [0xfd, 0xe7, 0x25]);
  assert.deepEqual(seqColor(5), b);
  assert.deepEqual(seqColor(Number.NaN), a);
});

test("reproducción: interpolación en el tiempo y recorte en los extremos", () => {
  const pts: TrajPoint[] = [[-77, -9, 4000, 0, 0, 0], [-77.01, -9.01, 3900, 2, 10, 50]];
  assert.deepEqual(positionAt(pts, -1), pts[0]);
  assert.deepEqual(positionAt(pts, 9), pts[1]);
  const m = positionAt(pts, 1)!;
  assert.ok(Math.abs(m[2] - 3950) < 1e-9 && Math.abs(m[4] - 5) < 1e-9);
  assert.equal(positionAt([], 1), null);
});

test("alternancia de modos: trayectoria, vóxel y superficie comparten coordenadas y alturas", () => {
  const mesh: GridMesh = { width: 3, height: 3, bbox: [-77.3, -9.3, -77.2, -9.2], min: 1000, max: 1200,
    heights: [1000, 1100, 1200, 1000, 1100, 1200, 1000, 1100, 1200], extent_m: [11000, 11000] };
  const v = voxelize(mesh, 100, 1);
  assert.equal(v.step, 1);
  // centro de la celda (1,1) en coordenadas geográficas → misma posición de escena que el vóxel
  const [x, z] = lonLatToScene(mesh, -77.25, -9.25);
  assert.ok(Math.abs(x - v.x[4]) < 1e-9 && Math.abs(z - v.z[4]) < 1e-9);
  assert.equal(sceneY(mesh, 1100, 2), (1100 - 1000) * sceneScale(mesh) * 2);
});

test("leyenda: marcas redondas dentro del rango", () => {
  assert.deepEqual(legendTicks(0, 40, 4), [0, 10, 20, 30, 40]);
  assert.deepEqual(legendTicks(5, 5), [5]);
});

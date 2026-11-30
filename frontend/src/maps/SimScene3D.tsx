import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { cellToScene, contours, type GridMesh, lonLatToScene, positionAt, sceneScale, sceneToLonLat, sceneY, seqColor,
  type TrajPoint, voxelize } from "./simGeometry";
import { HYPSO_LUT, NO_DATA_COLOR, hexToRgb } from "./terrainPalette";

/* NEURO_3D_SCENE + NEURO_VOXEL_RENDERER (misión 2.2, fase 2).
   - Modo «cientifico»: superficie continua del DEM con curvas de nivel.
   - Modo «voxel»: columnas de bloques con UNA InstancedMesh (nunca miles de objetos sueltos).
   Ambos usan la misma malla, la misma escala horizontal y las mismas coordenadas: el vóxel solo cambia la
   apariencia. La física (fases 5+) usa el DEM del servidor a resolución completa, no esta malla visual.
   Render bajo demanda: sin bucle continuo (el equipo de 4 GB dibuja por software). */

export type SimMode = "cientifico" | "voxel";
export interface PickedPoint { lon: number; lat: number; col: number; row: number; elevation: number }
export interface SimTrajectory { id: number; puntos: TrajPoint[]; masa_kg: number; motivo_fin: string }
export interface ReachCell { lon: number; lat: number; frecuencia_paso: number; v_p95: number; e_p95_kj: number }
export interface ObstacleFeature {
  geometry: { type: string; coordinates: unknown };
  properties: { id?: string; tipo?: string; nombre?: string | null; simulado?: boolean; fraccion_arborea?: number };
}
export interface BarrierLine { nombre?: string; coordinates: number[][]; altura_m: number }
export type CellMetric = "frecuencia_paso" | "v_p95" | "e_p95_kj";

export interface Overlays {
  trajectories?: SimTrajectory[];
  colorBy?: "velocidad" | "energia";
  colorRange?: [number, number];
  playT?: number;
  showVectors?: boolean;
  cells?: ReachCell[];
  cellMetric?: CellMetric | null;
  cellRange?: [number, number];
  cellSizeDeg?: [number, number];
  obstacles?: ObstacleFeature[];
  barriers?: BarrierLine[];
  draftBarrier?: number[][];
}

interface Props extends Overlays {
  mesh: GridMesh;
  mode: SimMode;
  exaggeration: number;
  showContours: boolean;
  contourInterval: number;
  maxVoxels: number;
  picked?: PickedPoint | null;
  onPick?: (p: PickedPoint) => void;
}

interface S {
  renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls;
  render: () => void; terrain?: THREE.Object3D; contours?: THREE.Object3D; marker?: THREE.Object3D;
  trajs?: THREE.Object3D; cells?: THREE.Object3D; obstacles?: THREE.Object3D; barriers?: THREE.Object3D;
  rocks?: THREE.Object3D;
}

/** Colores fijos de los obstáculos (con leyenda en la página). */
export const OBSTACLE_COLORS: Record<string, number> = {
  vivienda: 0xe8590c, edificacion: 0x8d5524, carretera: 0x343a40, camino: 0xc9a66b, muro: 0x9c1c1c, cerco: 0x6c757d,
  elemento_topografico: 0x5f3dc4, cobertura_arborea: 0x2b8a3e, simulado: 0xd6336c,
};

/** Altura (m) de la malla visual en (lon, lat): vecino más próximo (solo para apoyar capas sin elevación propia). */
function meshHeightAt(mesh: GridMesh, lon: number, lat: number): number {
  const [minx, miny, maxx, maxy] = mesh.bbox;
  const c = Math.min(mesh.width - 1, Math.max(0, Math.round((lon - minx) / (maxx - minx) * (mesh.width - 1))));
  const r = Math.min(mesh.height - 1, Math.max(0, Math.round((maxy - lat) / (maxy - miny) * (mesh.height - 1))));
  return mesh.heights[r * mesh.width + c];
}

function inBbox(mesh: GridMesh, lon: number, lat: number) {
  const [minx, miny, maxx, maxy] = mesh.bbox;
  return lon >= minx && lon <= maxx && lat >= miny && lat <= maxy;
}

function lineCoords(g: ObstacleFeature["geometry"]): number[][][] {
  const c = g.coordinates as number[][] | number[][][];
  if (g.type === "LineString") return [c as number[][]];
  if (g.type === "Polygon" || g.type === "MultiLineString") return c as number[][][];
  return [];
}

const NO_DATA = hexToRgb(NO_DATA_COLOR);

function dispose(o: THREE.Object3D | undefined) {
  o?.traverse((n) => {
    const m = n as THREE.Mesh;
    m.geometry?.dispose();
    const mat = m.material as THREE.Material | THREE.Material[] | undefined;
    (Array.isArray(mat) ? mat : mat ? [mat] : []).forEach((x) => x.dispose());
  });
  o?.parent?.remove(o);
}

function hypso(mesh: GridMesh, h: number): [number, number, number] {
  const j = Math.round(Math.min(1, Math.max(0, (h - mesh.min) / Math.max(1, mesh.max - mesh.min))) * 255) * 3;
  return [HYPSO_LUT[j], HYPSO_LUT[j + 1], HYPSO_LUT[j + 2]];
}

export default function SimScene3D({ mesh, mode, exaggeration, showContours, contourInterval, maxVoxels, picked, onPick,
  trajectories, colorBy = "velocidad", colorRange = [0, 1], playT, showVectors, cells, cellMetric, cellRange = [0, 1],
  cellSizeDeg, obstacles, barriers, draftBarrier }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const s = useRef<S | null>(null);
  const pickRef = useRef(onPick);
  pickRef.current = onPick;
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string>("");

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true, powerPreference: "low-power" });
    } catch {
      setError("Este navegador no pudo iniciar WebGL: el simulador 3D no está disponible en este equipo.");
      return;
    }
    renderer.setPixelRatio(1);
    // Fondo transparente en tema oscuro. Solo visual: no afecta la física.
    if (document.documentElement.getAttribute("data-theme") === "dark") renderer.setClearColor(0x000000, 0); else renderer.setClearColor(0xcfdce8, 1);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, 1, 0.5, 2000);
    camera.position.set(0, 90, 120);
    scene.add(new THREE.AmbientLight(0xffffff, 0.8));
    const sun = new THREE.DirectionalLight(0xffffff, 1.5);
    sun.position.set(-60, 120, 40);
    scene.add(sun);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = false;
    controls.maxPolarAngle = Math.PI / 2 - 0.02;
    controls.minDistance = 10;
    controls.maxDistance = 500;
    let frame = 0;
    const render = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; renderer.render(scene, camera); });
    };
    controls.addEventListener("change", render);
    el.appendChild(renderer.domElement);
    const resize = () => {
      const w = Math.max(200, el.clientWidth), h = Math.max(260, el.clientHeight);
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      render();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(el);
    resize();
    // Selección del punto: clic sin arrastre → rayo contra el terreno visible.
    let down: [number, number] | null = null;
    const onDown = (e: PointerEvent) => { down = [e.clientX, e.clientY]; };
    const onUp = (e: PointerEvent) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
      const st = s.current;
      if (!st?.terrain) return;
      const r = renderer.domElement.getBoundingClientRect();
      const ndc = new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      const ray = new THREE.Raycaster();
      ray.setFromCamera(ndc, camera);
      const hit = ray.intersectObject(st.terrain, true)[0];
      if (hit) pickRef.current?.({ ...sceneToLonLat(meshRef.current!, hit.point.x, hit.point.z), elevation: NaN });
    };
    renderer.domElement.addEventListener("pointerdown", onDown);
    renderer.domElement.addEventListener("pointerup", onUp);
    s.current = { renderer, scene, camera, controls, render };
    return () => {
      if (frame) cancelAnimationFrame(frame);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown);
      renderer.domElement.removeEventListener("pointerup", onUp);
      controls.dispose();
      dispose(s.current?.terrain); dispose(s.current?.contours); dispose(s.current?.marker);
      dispose(s.current?.trajs); dispose(s.current?.cells); dispose(s.current?.obstacles); dispose(s.current?.barriers);
      dispose(s.current?.rocks);
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
      s.current = null;
    };
  }, []);

  const meshRef = useRef<GridMesh | null>(null);
  meshRef.current = mesh;

  // Terreno (según el modo) y curvas de nivel.
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.terrain); dispose(st.contours);
    st.terrain = undefined; st.contours = undefined;
    const k = sceneScale(mesh);
    const vs = k * exaggeration;
    const [ex, ez] = mesh.extent_m;
    if (mode === "cientifico") {
      const geo = new THREE.PlaneGeometry(ex * k, ez * k, mesh.width - 1, mesh.height - 1);
      geo.rotateX(-Math.PI / 2);
      const pos = geo.getAttribute("position") as THREE.BufferAttribute;
      const col = new Float32Array(mesh.width * mesh.height * 3);
      for (let i = 0; i < mesh.heights.length; i++) {
        pos.setY(i, (mesh.heights[i] - mesh.min) * vs);
        const c = mesh.valid && !mesh.valid[i] ? NO_DATA : hypso(mesh, mesh.heights[i]);
        col.set(c, i * 3);
      }
      geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
      geo.computeVertexNormals();
      st.terrain = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ vertexColors: true }));
      setInfo(`Superficie continua: ${mesh.width}×${mesh.height} vértices.`);
    } else {
      const v = voxelize(mesh, maxVoxels);
      const box = new THREE.BoxGeometry(1, 1, 1);
      box.translate(0, 0.5, 0);                               // la base del bloque en y = 0
      const inst = new THREE.InstancedMesh(box, new THREE.MeshLambertMaterial(), v.count);
      const m4 = new THREE.Matrix4();
      const color = new THREE.Color();
      const sx = v.size_m[0] * k * 0.98, sz = v.size_m[1] * k * 0.98;
      for (let i = 0; i < v.count; i++) {
        const hgt = Math.max(0.05, (v.top[i] - mesh.min) * vs + v.layer_m * vs);
        m4.makeScale(sx, hgt, sz).setPosition(v.x[i], 0, v.z[i]);
        inst.setMatrixAt(i, m4);
        const c = hypso(mesh, v.height[i]);
        inst.setColorAt(i, color.setRGB(c[0], c[1], c[2]));
      }
      inst.instanceMatrix.needsUpdate = true;
      if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
      st.terrain = inst;
      setInfo(`Vóxel: ${v.count.toLocaleString("es-PE")} columnas · ${Math.round(v.size_m[0])} × ${Math.round(v.size_m[1])} m · capas de ${v.layer_m} m (cuantización solo visual).`);
    }
    st.scene.add(st.terrain);
    if (showContours) {
      const segs = contours(mesh, contourInterval);
      const pts: number[] = [];
      segs.forEach((seg, level) => {
        const y = (level - mesh.min) * vs + 0.15;
        for (let i = 0; i < seg.length; i += 4) {
          const [x1, z1] = cellToScene(mesh, seg[i], seg[i + 1]);
          const [x2, z2] = cellToScene(mesh, seg[i + 2], seg[i + 3]);
          pts.push(x1, y, z1, x2, y, z2);
        }
      });
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
      st.contours = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x3b2f2a, transparent: true, opacity: 0.55 }));
      st.scene.add(st.contours);
    }
    st.render();
  }, [mesh, mode, exaggeration, showContours, contourInterval, maxVoxels]);

  // Marcador del punto elegido.
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.marker);
    st.marker = undefined;
    if (picked) {
      const k = sceneScale(mesh);
      const [x, z] = lonLatToScene(mesh, picked.lon, picked.lat);
      const y = (mesh.heights[picked.row * mesh.width + picked.col] - mesh.min) * k * exaggeration;
      const g = new THREE.Group();
      const pin = new THREE.Mesh(new THREE.ConeGeometry(0.9, 3, 10), new THREE.MeshBasicMaterial({ color: 0xd50000 }));
      pin.rotation.x = Math.PI;
      pin.position.set(x, y + 2.2, z);
      g.add(pin);
      st.scene.add(g);
      st.marker = g;
    }
    st.render();
  }, [picked, mesh, exaggeration, mode]);

  // Trayectorias del motor: UNA LineSegments con colores por vértice (velocidad o energía, con leyenda en la página).
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.trajs);
    st.trajs = undefined;
    if (trajectories?.length) {
      const pos: number[] = [], col: number[] = [];
      const [lo, hi] = colorRange;
      const span = Math.max(1e-9, hi - lo);
      for (const tr of trajectories) {
        const p = tr.puntos;
        for (let i = 1; i < p.length; i++) {
          for (const q of [p[i - 1], p[i]]) {
            const [x, z] = lonLatToScene(mesh, q[0], q[1]);
            pos.push(x, sceneY(mesh, q[2], exaggeration) + 0.25, z);
            col.push(...seqColor(((colorBy === "energia" ? q[5] : q[4]) - lo) / span));
          }
        }
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      st.trajs = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ vertexColors: true }));
      st.scene.add(st.trajs);
    }
    st.render();
  }, [trajectories, colorBy, colorRange, mesh, exaggeration]);

  // Rocas en reproducción (posición en el instante playT) y vectores de velocidad (modo científico).
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.rocks);
    st.rocks = undefined;
    if (trajectories?.length && playT != null) {
      const k = sceneScale(mesh);
      const g = new THREE.Group();
      const geo = mode === "voxel" ? new THREE.BoxGeometry(1, 1, 1) : new THREE.SphereGeometry(0.5, 10, 8);
      const inst = new THREE.InstancedMesh(geo, new THREE.MeshLambertMaterial({ color: 0x5c5c5c }), trajectories.length);
      const m4 = new THREE.Matrix4();
      const vec: number[] = [];
      const size = 0.9;
      trajectories.forEach((tr, i) => {
        const p = positionAt(tr.puntos, playT);
        if (!p) return;
        const [x, z] = lonLatToScene(mesh, p[0], p[1]);
        const y = sceneY(mesh, p[2], exaggeration) + size / 2 + 0.25;
        m4.makeScale(size, size, size).setPosition(x, y, z);
        inst.setMatrixAt(i, m4);
        if (showVectors && mode === "cientifico" && p[4] > 0.1) {
          const q = positionAt(tr.puntos, playT + 0.2);
          if (q) {
            const [x2, z2] = lonLatToScene(mesh, q[0], q[1]);
            const d = new THREE.Vector3(x2 - x, sceneY(mesh, q[2], exaggeration) + size / 2 + 0.25 - y, z2 - z);
            if (d.length() > 0) {
              d.normalize().multiplyScalar(Math.min(12, p[4] * k * 40));   // longitud ∝ velocidad (40 s de recorrido)
              vec.push(x, y, z, x + d.x, y + d.y, z + d.z);
            }
          }
        }
      });
      inst.instanceMatrix.needsUpdate = true;
      g.add(inst);
      if (vec.length) {
        const vg = new THREE.BufferGeometry();
        vg.setAttribute("position", new THREE.Float32BufferAttribute(vec, 3));
        g.add(new THREE.LineSegments(vg, new THREE.LineBasicMaterial({ color: 0xc92a2a })));
      }
      st.scene.add(g);
      st.rocks = g;
    }
    st.render();
  }, [trajectories, playT, showVectors, mode, mesh, exaggeration]);

  // Zona alcanzada: una baldosa por celda del DEM (nunca más fina), color por la métrica elegida.
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.cells);
    st.cells = undefined;
    if (cells?.length && cellMetric && cellSizeDeg) {
      const k = sceneScale(mesh);
      const [minx, miny, maxx, maxy] = mesh.bbox;
      const sx = cellSizeDeg[0] / (maxx - minx) * mesh.extent_m[0] * k;
      const sz = cellSizeDeg[1] / (maxy - miny) * mesh.extent_m[1] * k;
      const inst = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1),
        new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.75 }), cells.length);
      const m4 = new THREE.Matrix4();
      const c = new THREE.Color();
      const span = Math.max(1e-9, cellRange[1] - cellRange[0]);
      cells.forEach((cell, i) => {
        const [x, z] = lonLatToScene(mesh, cell.lon, cell.lat);
        const y = sceneY(mesh, meshHeightAt(mesh, cell.lon, cell.lat), exaggeration) + 0.35;
        m4.makeScale(sx, 0.12, sz).setPosition(x, y, z);
        inst.setMatrixAt(i, m4);
        const rgb = seqColor((cell[cellMetric] - cellRange[0]) / span);
        inst.setColorAt(i, c.setRGB(rgb[0], rgb[1], rgb[2]));
      });
      inst.instanceMatrix.needsUpdate = true;
      if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
      st.cells = inst;
      st.scene.add(inst);
    }
    st.render();
  }, [cells, cellMetric, cellRange, cellSizeDeg, mesh, exaggeration]);

  // Obstáculos: SIN efecto físico; solo representación con procedencia (viviendas, vías, muros, árboles).
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.obstacles);
    st.obstacles = undefined;
    if (obstacles?.length) {
      const k = sceneScale(mesh);
      const g = new THREE.Group();
      const blocks: { x: number; y: number; z: number; sx: number; sz: number; h: number; color: number }[] = [];
      const lines: Record<number, number[]> = {};
      for (const f of obstacles) {
        const p = f.properties;
        const color = p.simulado ? OBSTACLE_COLORS.simulado : OBSTACLE_COLORS[p.tipo ?? ""] ?? 0x868e96;
        if (f.geometry.type === "Point") {
          const [lon, lat] = f.geometry.coordinates as number[];
          if (!inBbox(mesh, lon, lat)) continue;
          const [x, z] = lonLatToScene(mesh, lon, lat);
          const y = sceneY(mesh, meshHeightAt(mesh, lon, lat), exaggeration);
          const s0 = p.tipo === "cobertura_arborea" ? 0.35 + 0.4 * (p.fraccion_arborea ?? 1) : 0.6;
          blocks.push({ x, y, z, sx: s0, sz: s0, h: s0 * 1.4, color });
        } else if ((p.tipo === "vivienda" || p.tipo === "edificacion") && f.geometry.type === "Polygon") {
          const ring = (f.geometry.coordinates as number[][][])[0];
          const lons = ring.map((q) => q[0]), lats = ring.map((q) => q[1]);
          const lon = (Math.min(...lons) + Math.max(...lons)) / 2, lat = (Math.min(...lats) + Math.max(...lats)) / 2;
          if (!inBbox(mesh, lon, lat)) continue;
          const [x, z] = lonLatToScene(mesh, lon, lat);
          const [x1, z1] = lonLatToScene(mesh, Math.min(...lons), Math.max(...lats));
          const [x2, z2] = lonLatToScene(mesh, Math.max(...lons), Math.min(...lats));
          // Altura visual fija de 6 m (la fuente no documenta alturas): solo para verla.
          blocks.push({ x, y: sceneY(mesh, meshHeightAt(mesh, lon, lat), exaggeration), z,
            sx: Math.max(0.25, Math.abs(x2 - x1)), sz: Math.max(0.25, Math.abs(z2 - z1)), h: Math.max(0.3, 6 * k * exaggeration), color });
        } else {
          for (const line of lineCoords(f.geometry)) {
            const arr = (lines[color] ??= []);
            for (let i = 1; i < line.length; i++) {
              for (const q of [line[i - 1], line[i]]) {
                const [x, z] = lonLatToScene(mesh, q[0], q[1]);
                arr.push(x, sceneY(mesh, meshHeightAt(mesh, q[0], q[1]), exaggeration) + 0.2, z);
              }
            }
          }
        }
      }
      if (blocks.length) {
        const box = new THREE.BoxGeometry(1, 1, 1);
        box.translate(0, 0.5, 0);
        const inst = new THREE.InstancedMesh(box, new THREE.MeshLambertMaterial(), blocks.length);
        const m4 = new THREE.Matrix4();
        const c = new THREE.Color();
        blocks.forEach((b, i) => {
          inst.setMatrixAt(i, m4.makeScale(b.sx, b.h, b.sz).setPosition(b.x, b.y, b.z));
          inst.setColorAt(i, c.setHex(b.color));
        });
        inst.instanceMatrix.needsUpdate = true;
        if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
        g.add(inst);
      }
      for (const [color, arr] of Object.entries(lines)) {
        const lg = new THREE.BufferGeometry();
        lg.setAttribute("position", new THREE.Float32BufferAttribute(arr, 3));
        g.add(new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: Number(color) })));
      }
      st.obstacles = g;
      st.scene.add(g);
    }
    st.render();
  }, [obstacles, mesh, exaggeration]);

  // Barreras HIPOTÉTICAS (escenario D) y la que se está dibujando: cerco rojo con su altura declarada.
  useEffect(() => {
    const st = s.current;
    if (!st) return;
    dispose(st.barriers);
    st.barriers = undefined;
    const all = [...(barriers ?? []).map((b) => ({ ...b, color: 0xe03131 })),
      ...(draftBarrier && draftBarrier.length ? [{ coordinates: draftBarrier, altura_m: 3, color: 0xf08c00 }] : [])];
    if (all.length) {
      const k = sceneScale(mesh);
      const g = new THREE.Group();
      for (const b of all) {
        const pts: number[] = [];
        const top = b.altura_m * k * exaggeration;
        const base = b.coordinates.map((q) => {
          const [x, z] = lonLatToScene(mesh, q[0], q[1]);
          return [x, sceneY(mesh, meshHeightAt(mesh, q[0], q[1]), exaggeration) + 0.2, z];
        });
        base.forEach((p, i) => {
          pts.push(p[0], p[1], p[2], p[0], p[1] + Math.max(0.4, top), p[2]);
          if (i) {
            const q = base[i - 1];
            pts.push(q[0], q[1], q[2], p[0], p[1], p[2], q[0], q[1] + Math.max(0.4, top), q[2], p[0], p[1] + Math.max(0.4, top), p[2]);
          }
        });
        const lg = new THREE.BufferGeometry();
        lg.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
        g.add(new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ color: b.color })));
      }
      st.barriers = g;
      st.scene.add(g);
    }
    st.render();
  }, [barriers, draftBarrier, mesh, exaggeration]);

  if (error) return <div className="notice notice-danger" role="alert">{error}</div>;
  return (
    <div>
      <div ref={host} style={{ width: "100%", height: 520, borderRadius: 12, overflow: "hidden", touchAction: "none" }}
        aria-label="Simulador 3D: arrastre para rotar, rueda para acercar, clic para elegir el punto de inicio" />
      <p className="small muted" style={{ margin: "6px 0 0" }}>{info}</p>
    </div>
  );
}

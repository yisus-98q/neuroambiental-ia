import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import {
  DAMAGE_COLORS, FS_NONE, type Fluid, hexToRgb01, lodStride, MATERIAL_COLORS, ROUTE_COLORS, UNKNOWN_COLOR, VEG_COLOR,
  WATER_MIN_DRAW_M, waterColor,
} from "./neurosimPalette";

/* Visor del mundo de bloques NEUROSIM. SOLO representa: el agua llega calculada por el backend
   (/api/neurosim/lluvia) y aquí únicamente se dibuja.
   - Una InstancedMesh por sector (32×32) y material; una más para el agua.
   - Nivel de detalle: en dominios grandes o en modo rendimiento, bloques de 2×2 celdas
     (altura = máxima del bloque; material = el de la celda más alta; agua = profundidad media).
   - Render bajo demanda: al interactuar o al cambiar el fotograma; sin bucle en reposo.
   Escala: 1 unidad = 1 celda en horizontal; en vertical, metros / tamaño de celda (escala real 1:1). */

export interface WorldSector { ci: number; cj: number; z_dm: number[][]; material: number[][]; veg_pct: number[][] }
export interface WorldMaterial { key: string; nombre: string; indice: number }
export interface WorldData {
  n: number; celda_m: number; sector: number; semilla: number; procedencia: string; origen: string; estado: string;
  materiales: WorldMaterial[]; sectores: WorldSector[];
}

interface State {
  renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls;
  water: THREE.InstancedMesh; deco: THREE.Group; top: Float32Array; N: number; s: number; render: () => void;
}

/** Capa de color por celda: cls[k] = índice en colors; FS_NONE = sin capa (color del material). */
export interface Overlay { cls: Uint8Array; colors: string[] }
/** Vivienda: celda (i, j), pisos y nivel de daño potencial ilustrativo (0–3; null = sin evaluar). */
export interface HouseMark { i: number; j: number; pisos: number; nivel: number | null }
/** Ruta de evacuación: celdas [i, j] en orden; ok = llega a zona segura antes que el flujo. */
export interface RouteMark { ruta: number[][]; ok: boolean }

function disposeTree(o: THREE.Object3D) {
  o.traverse((x) => {
    const mesh = x as THREE.Mesh;
    mesh.geometry?.dispose?.();
    const mt = mesh.material as THREE.Material | THREE.Material[] | undefined;
    if (Array.isArray(mt)) mt.forEach((m) => m.dispose()); else mt?.dispose?.();
  });
}

/** terrainDelta: cambio del terreno calculado por el servidor (m por celda; cicatriz del huayco, erosión/depósito).
 *  overlay: capa de color por celda (factor de seguridad, zonas seguras…). houses / routes: caserío y evacuación. */
export default function NeurosimScene3D({ world, water, waterExag, perf, fluid = "agua", terrainDelta = null, overlay = null,
  houses = null, routes = null }: {
  world: WorldData; water: Float32Array | null; waterExag: number; perf: boolean; fluid?: Fluid;
  terrainDelta?: Float32Array | null; overlay?: Overlay | null; houses?: HouseMark[] | null; routes?: RouteMark[] | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const st = useRef<State | null>(null);

  // Terreno: se construye una vez por mundo (y al cambiar el modo rendimiento)
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const n = world.n, cell = world.celda_m, s = lodStride(n, perf), N = n / s, C = world.sector;
    // Capas completas desde los sectores
    const z = new Float32Array(n * n), mat = new Int8Array(n * n), veg = new Float32Array(n * n);
    for (const sec of world.sectores) for (let a = 0; a < C; a++) for (let b = 0; b < C; b++) {
      const k = (sec.ci * C + a) * n + sec.cj * C + b;
      z[k] = sec.z_dm[a][b] / 10 + (terrainDelta ? terrainDelta[k] : 0);
      mat[k] = sec.material[a][b]; veg[k] = sec.veg_pct[a][b] / 100;
    }
    // Bloques (con nivel de detalle s×s). Capa: la clase más desfavorable (índice menor) del bloque.
    const top = new Float32Array(N * N), bmat = new Int8Array(N * N), bveg = new Float32Array(N * N);
    const bover = new Uint8Array(N * N).fill(FS_NONE);
    for (let I = 0; I < N; I++) for (let J = 0; J < N; J++) {
      let zmax = -Infinity, mk = 0, vsum = 0, ov = FS_NONE;
      for (let a = 0; a < s; a++) for (let b = 0; b < s; b++) {
        const k = (I * s + a) * n + J * s + b;
        if (z[k] > zmax) { zmax = z[k]; mk = mat[k]; }
        vsum += veg[k];
        if (overlay && overlay.cls[k] < ov) ov = overlay.cls[k];
      }
      top[I * N + J] = zmax / cell; bmat[I * N + J] = mk; bveg[I * N + J] = vsum / (s * s); bover[I * N + J] = ov;
    }
    const overRgb = (overlay?.colors ?? []).map((c) => hexToRgb01(c));

    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const renderer = new THREE.WebGLRenderer({ antialias: !perf, alpha: true, powerPreference: "low-power" });
    renderer.setPixelRatio(perf ? 1 : Math.min(window.devicePixelRatio, 1.5));
    renderer.setSize(el.clientWidth, el.clientHeight);
    if (dark) renderer.setClearColor(0x000000, 0); else renderer.setClearColor(0xdfe7e2, 1);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    let relief = 0;                                  // bucle: Math.max(...top) desborda la pila con 65 536 valores
    for (let k = 0; k < top.length; k++) if (top[k] > relief) relief = top[k];
    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.5, n * 6);
    camera.position.set(n * 0.5, relief + n * 0.55, n * 1.45);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(n / 2, relief * 0.3, n / 2);
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.update();
    scene.add(new THREE.AmbientLight(0xffffff, 0.8));
    const sun = new THREE.DirectionalLight(0xffffff, 1.3);
    sun.position.set(-n * 0.4, n, n * 0.3);
    scene.add(sun);

    // Una InstancedMesh por (sector, material)
    const geom = new THREE.BoxGeometry(1, 1, 1);
    const mats = world.materiales.map(() => new THREE.MeshLambertMaterial());
    const vegRgb = hexToRgb01(VEG_COLOR);
    const baseRgb = world.materiales.map((m) => hexToRgb01(MATERIAL_COLORS[m.key] ?? UNKNOWN_COLOR));
    const CB = C / s;  // bloques por sector
    const groups = new Map<string, number[]>();
    for (let I = 0; I < N; I++) for (let J = 0; J < N; J++) {
      const key = `${Math.floor(I / CB)}:${Math.floor(J / CB)}:${bmat[I * N + J]}`;
      let g = groups.get(key);
      if (!g) groups.set(key, (g = []));
      g.push(I * N + J);
    }
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c3 = new THREE.Color();
    const BASE = -1;
    for (const [key, cells] of groups) {
      const mi = Number(key.split(":")[2]);
      const mesh = new THREE.InstancedMesh(geom, mats[mi] ?? mats[0], cells.length);
      cells.forEach((idx, k) => {
        const I = Math.floor(idx / N), J = idx % N, h = top[idx] - BASE;
        m4.compose(p.set(J * s + s / 2, BASE + h / 2, I * s + s / 2), q, sc.set(s, h, s));
        mesh.setMatrixAt(k, m4);
        const shade = ((I * 7 + J * 13) % 5) * 0.012;           // ligera variación entre bloques vecinos
        const oc = overRgb[bover[idx]];
        if (oc) {
          mesh.setColorAt(k, c3.setRGB(oc[0] - shade, oc[1] - shade, oc[2] - shade));
        } else {
          const [r, g, b] = baseRgb[mi] ?? hexToRgb01(UNKNOWN_COLOR), v = bveg[idx] * 0.65;
          mesh.setColorAt(k, c3.setRGB(r + (vegRgb[0] - r) * v - shade, g + (vegRgb[1] - g) * v - shade, b + (vegRgb[2] - b) * v - shade));
        }
      });
      mesh.matrixAutoUpdate = false;
      scene.add(mesh);
    }

    // Agua: se rellena por fotograma
    const waterMesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1),
      new THREE.MeshLambertMaterial({ transparent: true, opacity: 0.82, depthWrite: false }), N * N);
    waterMesh.setColorAt(0, c3.set(0xffffff));      // crea el búfer de color antes de compilar el sombreador
    waterMesh.count = 0;
    scene.add(waterMesh);
    const deco = new THREE.Group();                 // viviendas y rutas (se rehacen con sus datos)
    scene.add(deco);

    const render = () => renderer.render(scene, camera);
    controls.addEventListener("change", render);
    const onResize = () => {
      renderer.setSize(el.clientWidth, el.clientHeight);
      camera.aspect = el.clientWidth / el.clientHeight; camera.updateProjectionMatrix(); render();
    };
    window.addEventListener("resize", onResize);
    st.current = { renderer, scene, camera, controls, water: waterMesh, deco, top, N, s, render };
    render();
    return () => {
      window.removeEventListener("resize", onResize);
      controls.dispose();
      scene.traverse((o) => {
        const mesh = o as THREE.Mesh;
        mesh.geometry?.dispose?.();
        const mt = mesh.material as THREE.Material | THREE.Material[] | undefined;
        if (Array.isArray(mt)) mt.forEach((x) => x.dispose()); else mt?.dispose?.();
      });
      renderer.dispose();
      el.removeChild(renderer.domElement);
      st.current = null;
    };
  }, [world, perf, terrainDelta, overlay]);

  // Agua del fotograma actual (profundidad en m por celda, fila mayor)
  useEffect(() => {
    const S = st.current;
    if (!S) return;
    const { N, s, top } = S, n = world.n, cell = world.celda_m;
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), sc = new THREE.Vector3(), p = new THREE.Vector3(), c3 = new THREE.Color();
    let k = 0;
    if (water) {
      for (let I = 0; I < N; I++) for (let J = 0; J < N; J++) {
        let d = 0;
        for (let a = 0; a < s; a++) for (let b = 0; b < s; b++) d += water[(I * s + a) * n + J * s + b];
        d /= s * s;
        if (d < WATER_MIN_DRAW_M) continue;
        const th = Math.max((d * waterExag) / cell, 0.03);
        m4.compose(p.set(J * s + s / 2, top[I * N + J] + th / 2, I * s + s / 2), q, sc.set(s, th, s));
        S.water.setMatrixAt(k, m4);
        S.water.setColorAt(k, c3.set(waterColor(d, fluid)));
        k++;
      }
    }
    S.water.count = k;
    S.water.instanceMatrix.needsUpdate = true;
    if (S.water.instanceColor) S.water.instanceColor.needsUpdate = true;
    S.render();
  }, [water, waterExag, world, fluid, terrainDelta, overlay, perf]);   // tras reconstruir el terreno, se redibuja el flujo

  // Viviendas (cuerpo + techo, color = daño potencial) y rutas de evacuación (líneas sobre el terreno)
  useEffect(() => {
    const S = st.current;
    if (!S) return;
    const { N, s, top, deco } = S;
    for (const c of [...deco.children]) { deco.remove(c); disposeTree(c); }
    const blockTop = (i: number, j: number) => top[Math.min(N - 1, Math.floor(i / s)) * N + Math.min(N - 1, Math.floor(j / s))];
    if (houses?.length) {
      const body = new THREE.InstancedMesh(new THREE.BoxGeometry(0.72, 1, 0.72), new THREE.MeshLambertMaterial(), houses.length);
      const roof = new THREE.InstancedMesh(new THREE.ConeGeometry(0.62, 0.42, 4), new THREE.MeshLambertMaterial({ color: 0x9c4a3a }), houses.length);
      const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), rq = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 4);
      const sc = new THREE.Vector3(), p = new THREE.Vector3(), c3 = new THREE.Color();
      houses.forEach((h, k) => {
        const base = blockTop(h.i, h.j), hh = 0.45 * h.pisos;
        body.setMatrixAt(k, m4.compose(p.set(h.j + 0.5, base + hh / 2, h.i + 0.5), q, sc.set(1, hh, 1)));
        body.setColorAt(k, c3.set(h.nivel === null ? "#eeeeea" : DAMAGE_COLORS[h.nivel]));
        roof.setMatrixAt(k, m4.compose(p.set(h.j + 0.5, base + hh + 0.21, h.i + 0.5), rq, sc.set(1, 1, 1)));
      });
      deco.add(body, roof);
    }
    if (routes?.length) {
      const pos: number[] = [], col: number[] = [];
      for (const r of routes) {
        const [cr, cg, cb] = hexToRgb01(r.ok ? ROUTE_COLORS.ok : ROUTE_COLORS.no);
        for (let k = 0; k + 1 < r.ruta.length; k++) {
          const [i0, j0] = r.ruta[k], [i1, j1] = r.ruta[k + 1];
          pos.push(j0 + 0.5, blockTop(i0, j0) + 0.25, i0 + 0.5, j1 + 0.5, blockTop(i1, j1) + 0.25, i1 + 0.5);
          col.push(cr, cg, cb, cr, cg, cb);
        }
      }
      const g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
      deco.add(new THREE.LineSegments(g, new THREE.LineBasicMaterial({ vertexColors: true, depthTest: false })));
    }
    S.render();
  }, [houses, routes, world, perf, terrainDelta, overlay]);

  return <div ref={box} style={{ position: "absolute", inset: 0 }} />;
}

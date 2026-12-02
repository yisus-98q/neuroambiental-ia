import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

/* Escena vóxel de la ciudad sintética (NEURO 3D LAB · escenarios).
   Rendimiento: una InstancedMesh por tipo de objeto (terreno, casas, techos, troncos, copas, flujo, rocas),
   partículas como THREE.Points y renderizado solo mientras hay animación o interacción. Todo es visual:
   la física se calcula en el servidor y aquí solo se reproduce. */

export interface CityData {
  n: number; celda_m: number; alturas: number[][]; rio: number[][]; via: number[][]; puente: number[][];
  arboles: number[][]; cultivos: number[][]; casas: { id: number; i: number; j: number; pisos: number }[]; muro: number[][];
}
export interface SimData {
  fenomeno: string; tipo: "trayectorias" | "flujo"; trayectorias?: number[][][]; fotogramas?: number[][][];
  polvo: number[][]; exposicion: { id: number; categoria: string }[]; medidas: string[];
}
export interface Layers { arboles: boolean; casas: boolean; fenomeno: boolean; polvo: boolean; exposicion: boolean }

const H = 0.1;   // metros -> unidades de escena en vertical (1 celda = 1 unidad = 10 m)
const EXPO: Record<string, number> = { alta: 0xf28b82, intermedia: 0xe9c46a, baja: 0x8fe0b0 };
const FLOW_COLOR: Record<string, number> = { polvo: 0xcdb98f, huayco: 0x7a5a3a, inundacion: 0x4aa3a8, deslizamiento: 0x8b6b4a };

function key(a: number[]) { return `${a[0]},${a[1]}`; }

export default function ScenarioScene3D({ city, sim, frame, layers, playing, perf, hora = 11, sombras = false }: {
  city: CityData; sim: SimData | null; frame: number; layers: Layers; playing: boolean; perf: boolean; hora?: number; sombras?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const st = useRef<{
    renderer: THREE.WebGLRenderer; scene: THREE.Scene; camera: THREE.PerspectiveCamera; controls: OrbitControls;
    houses: THREE.InstancedMesh; roofs: THREE.InstancedMesh; trunks: THREE.InstancedMesh; crowns: THREE.InstancedMesh;
    flow: THREE.InstancedMesh; rocks: THREE.InstancedMesh; wall: THREE.InstancedMesh; dust: THREE.Points;
    top: Float32Array; render: () => void; raf: number; t0: number; sun: THREE.DirectionalLight; amb: THREE.AmbientLight;
  } | null>(null);

  // Construcción de la ciudad (una vez por ciudad)
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const n = city.n;
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    const renderer = new THREE.WebGLRenderer({ antialias: !perf, alpha: true, powerPreference: "low-power" });
    renderer.setPixelRatio(perf ? 1 : Math.min(window.devicePixelRatio, 1.5));
    renderer.setSize(el.clientWidth, el.clientHeight);
    if (dark) renderer.setClearColor(0x000000, 0); else renderer.setClearColor(0xdfe7e2, 1);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(45, el.clientWidth / el.clientHeight, 0.5, 600);
    camera.position.set(n * 0.5, 55, n * 1.35);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(n / 2, 6, n / 2);
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.update();
    const amb = new THREE.AmbientLight(0xffffff, 0.75);
    scene.add(amb);
    const sun = new THREE.DirectionalLight(0xffffff, 1.4);
    sun.position.set(-40, 80, 30);
    sun.target.position.set(n / 2, 0, n / 2);
    sun.shadow.mapSize.set(1024, 1024);
    Object.assign(sun.shadow.camera, { left: -n * 0.75, right: n * 0.75, top: n * 0.75, bottom: -n * 0.75, near: 1, far: 300 });
    scene.add(sun, sun.target);

    // Terreno vóxel: columnas
    const top = new Float32Array(n * n);
    const types = new Map<string, number>();
    for (const c of city.cultivos) types.set(key(c), 0xc9b458);
    for (const c of city.via) types.set(key(c), 0x6e6a62);
    for (const c of city.rio) types.set(key(c), 0x3f8f95);
    for (const c of city.puente) types.set(key(c), 0x8a6a4a);
    const col = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial(), n * n);
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3(), c3 = new THREE.Color();
    let k = 0;
    const maxH = Math.max(...city.alturas.flat());
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
      const hgt = Math.max(0.5, city.alturas[i][j] * H);
      top[i * n + j] = hgt;
      s.set(1, hgt, 1); p.set(j + 0.5, hgt / 2, i + 0.5);
      m.compose(p, q, s); col.setMatrixAt(k, m);
      const t = types.get(`${i},${j}`);
      const rel = city.alturas[i][j] / maxH;
      c3.setHex(t ?? (rel > 0.55 ? 0x8d8a80 : rel > 0.3 ? 0x5f9e62 : 0x6fbf73));
      if (t === undefined) c3.offsetHSL(0, 0, ((i * 7 + j * 13) % 5) * 0.01);
      col.setColorAt(k++, c3);
    }
    col.receiveShadow = true;
    scene.add(col);

    // Casas (cuerpo + techo)
    const houses = new THREE.InstancedMesh(new THREE.BoxGeometry(0.7, 1, 0.7), new THREE.MeshLambertMaterial(), city.casas.length);
    const roofs = new THREE.InstancedMesh(new THREE.ConeGeometry(0.62, 0.45, 4), new THREE.MeshLambertMaterial({ color: 0x9c4a3a }), city.casas.length);
    city.casas.forEach((h, idx) => {
      const base = top[h.i * n + h.j];
      const hh = 0.45 * h.pisos;
      m.compose(p.set(h.j + 0.5, base + hh / 2, h.i + 0.5), q, s.set(1, hh, 1)); houses.setMatrixAt(idx, m);
      houses.setColorAt(idx, c3.setHex(0xeeeeea));
      const rq = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), Math.PI / 4);
      m.compose(p.set(h.j + 0.5, base + hh + 0.22, h.i + 0.5), rq, s.set(1, 1, 1)); roofs.setMatrixAt(idx, m);
    });
    houses.castShadow = roofs.castShadow = true;
    scene.add(houses, roofs);

    // Árboles (tronco + copa)
    const trunks = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.06, 0.08, 0.5, 5), new THREE.MeshLambertMaterial({ color: 0x6b4a2e }), city.arboles.length);
    const crowns = new THREE.InstancedMesh(new THREE.ConeGeometry(0.32, 0.8, 6), new THREE.MeshLambertMaterial({ color: 0x2f7d46 }), city.arboles.length);
    city.arboles.forEach(([i, j], idx) => {
      const base = top[i * n + j];
      m.compose(p.set(j + 0.5, base + 0.25, i + 0.5), q, s.set(1, 1, 1)); trunks.setMatrixAt(idx, m);
      m.compose(p.set(j + 0.5, base + 0.85, i + 0.5), q, s.set(1, 1, 1)); crowns.setMatrixAt(idx, m);
    });
    crowns.castShadow = trunks.castShadow = true;
    scene.add(trunks, crowns);

    // Muro hipotético (visible solo si la medida está activa)
    const wall = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 0.3, 0.35), new THREE.MeshLambertMaterial({ color: 0xbdb7a8 }), city.muro.length);
    city.muro.forEach(([i, j], idx) => { m.compose(p.set(j + 0.5, top[i * n + j] + 0.15, i + 0.5), q, s.set(1, 1, 1)); wall.setMatrixAt(idx, m); });
    wall.visible = false;
    scene.add(wall);

    // Capa de flujo, rocas y polvo (se rellenan por fotograma)
    const flow = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshLambertMaterial({ transparent: true, opacity: 0.85 }), n * n);
    flow.count = 0;
    const rocks = new THREE.InstancedMesh(new THREE.DodecahedronGeometry(0.28), new THREE.MeshLambertMaterial({ color: 0x5a5650 }), 80);
    rocks.count = 0;
    const dust = new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({ color: 0xcfc6b0, size: 0.35, transparent: true, opacity: 0.55, depthWrite: false }));
    scene.add(flow, rocks, dust);

    const render = () => renderer.render(scene, camera);
    controls.addEventListener("change", render);
    const onResize = () => { renderer.setSize(el.clientWidth, el.clientHeight); camera.aspect = el.clientWidth / el.clientHeight; camera.updateProjectionMatrix(); render(); };
    window.addEventListener("resize", onResize);
    st.current = { renderer, scene, camera, controls, houses, roofs, trunks, crowns, flow, rocks, wall, dust, top, render, raf: 0, t0: performance.now(), sun, amb };
    render();
    return () => {
      window.removeEventListener("resize", onResize);
      cancelAnimationFrame(st.current?.raf ?? 0);
      controls.dispose();
      scene.traverse((o) => { const mesh = o as THREE.Mesh; mesh.geometry?.dispose?.(); const mat = mesh.material as THREE.Material | undefined; mat?.dispose?.(); });
      renderer.dispose();
      el.removeChild(renderer.domElement);
      st.current = null;
    };
  }, [city, perf]);

  // Fotograma del fenómeno, capas y exposición
  useEffect(() => {
    const S = st.current;
    if (!S) return;
    const n = city.n;
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3(), c3 = new THREE.Color();
    S.trunks.visible = S.crowns.visible = layers.arboles;
    S.houses.visible = S.roofs.visible = layers.casas;
    S.wall.visible = !!sim?.medidas.includes("muro");
    // Exposición: color de cada casa
    const exp = new Map((sim?.exposicion ?? []).map((e) => [e.id, e.categoria]));
    city.casas.forEach((h, idx) => S.houses.setColorAt(idx, c3.setHex(layers.exposicion && exp.has(h.id) ? EXPO[exp.get(h.id)!] ?? 0xeeeeea : 0xeeeeea)));
    if (S.houses.instanceColor) S.houses.instanceColor.needsUpdate = true;
    // Flujo / rocas
    S.flow.count = 0; S.rocks.count = 0;
    if (sim && layers.fenomeno) {
      if (sim.tipo === "flujo" && sim.fotogramas?.length) {
        const fr = sim.fotogramas[Math.min(sim.fotogramas.length - 1, Math.floor(frame * (sim.fotogramas.length - 1)))];
        (S.flow.material as THREE.MeshLambertMaterial).color.setHex(FLOW_COLOR[sim.fenomeno] ?? 0x7a5a3a);
        (S.flow.material as THREE.MeshLambertMaterial).opacity = sim.fenomeno === "inundacion" ? 0.7 : sim.fenomeno === "polvo" ? 0.35 : 0.92;
        const dust = sim.fenomeno === "polvo";   // nube flotante: concentración relativa 0–1
        let k = 0;
        for (const [i, j, d] of fr) {
          const base = S.top[i * n + j];
          const hh = dust ? 0.4 + d * 2.5 : Math.max(0.08, Math.min(d, 8) * H * 1.5);
          m.compose(p.set(j + 0.5, base + (dust ? 1.5 : 0) + hh / 2, i + 0.5), q, s.set(1, hh, 1));
          S.flow.setMatrixAt(k++, m);
        }
        S.flow.count = k;
        S.flow.instanceMatrix.needsUpdate = true;
      } else if (sim.tipo === "trayectorias" && sim.trayectorias) {
        let k = 0;
        for (const path of sim.trayectorias.slice(0, 80)) {
          if (path.length < 2) continue;
          const f = frame * (path.length - 1);
          const a = path[Math.floor(f)], b = path[Math.min(path.length - 1, Math.floor(f) + 1)], t = f - Math.floor(f);
          const y = (S.top[a[0] * n + a[1]] * (1 - t) + S.top[b[0] * n + b[1]] * t) + 0.3;
          const rq = new THREE.Quaternion().setFromEuler(new THREE.Euler(f * 1.7, f * 1.1, 0));
          m.compose(p.set(a[1] * (1 - t) + b[1] * t + 0.5, y, a[0] * (1 - t) + b[0] * t + 0.5), rq, s.set(1, 1, 1));
          S.rocks.setMatrixAt(k++, m);
        }
        S.rocks.count = k;
        S.rocks.instanceMatrix.needsUpdate = true;
      }
    }
    // Polvo: partículas que suben y se dispersan a partir de la mitad de la animación (solo visual)
    const pts: number[] = [];
    if (sim && layers.polvo && frame > 0.3) {
      const life = (frame - 0.3) / 0.7;
      sim.polvo.forEach(([i, j, inten], e) => {
        const cnt = Math.round(4 + 10 * inten);
        for (let r = 0; r < cnt; r++) {
          const ang = (e * 31 + r * 47) % 360 * Math.PI / 180, rad = life * (0.5 + (r % 5) * 0.35);
          pts.push(j + 0.5 + Math.cos(ang) * rad, S.top[i * n + j] + 0.3 + life * (1 + (r % 3)), i + 0.5 + Math.sin(ang) * rad);
        }
      });
      (S.dust.material as THREE.PointsMaterial).opacity = 0.6 * (1 - life * 0.6);
    }
    S.dust.geometry.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    S.render();
  }, [city, sim, frame, layers]);

  // Ciclo de iluminación (solo visual): posición y color del sol según la hora; sombras opcionales
  useEffect(() => {
    const S = st.current;
    if (!S) return;
    const n = city.n;
    const ang = Math.PI * Math.min(1, Math.max(0, (hora - 6) / 12));         // 6 h → 18 h
    const elev = Math.sin(ang);
    S.sun.position.set(n / 2 + Math.cos(ang) * n * 1.2, 8 + elev * 90, n / 2 - n * 0.4);
    S.sun.intensity = 0.25 + 1.3 * Math.max(0, elev);
    S.sun.color.setHex(elev < 0.35 ? 0xffb37a : 0xffffff);                     // luz cálida al amanecer/atardecer
    S.amb.intensity = 0.35 + 0.45 * Math.max(0, elev);
    const on = sombras && !perf;
    if (S.renderer.shadowMap.enabled !== on) {
      S.renderer.shadowMap.enabled = on;
      S.sun.castShadow = on;
      S.scene.traverse((o) => { const m = (o as THREE.Mesh).material as THREE.Material | undefined; if (m) m.needsUpdate = true; });
    }
    S.render();
  }, [hora, sombras, perf, city]);

  // Balanceo suave de las copas mientras se reproduce (desactivado en modo rendimiento)
  useEffect(() => {
    const S = st.current;
    if (!S || !playing || perf || !layers.arboles) return;
    const m = new THREE.Matrix4(), s = new THREE.Vector3(1, 1, 1), p = new THREE.Vector3();
    const tick = () => {
      const t = (performance.now() - S.t0) / 1000;
      city.arboles.forEach(([i, j], idx) => {
        const rq = new THREE.Quaternion().setFromEuler(new THREE.Euler(Math.sin(t * 1.6 + i) * 0.06, 0, Math.cos(t * 1.3 + j) * 0.06));
        m.compose(p.set(j + 0.5, S.top[i * city.n + j] + 0.85, i + 0.5), rq, s);
        S.crowns.setMatrixAt(idx, m);
      });
      S.crowns.instanceMatrix.needsUpdate = true;
      S.render();
      S.raf = requestAnimationFrame(tick);
    };
    S.raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(S.raf);
  }, [playing, perf, layers.arboles, city]);

  return <div ref={box} style={{ position: "absolute", inset: 0 }} />;
}

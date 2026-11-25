import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { cellToScene, contours, type GridMesh, lonLatToScene, sceneScale, sceneToLonLat, voxelize } from "./simGeometry";
import { HYPSO_LUT, NO_DATA_COLOR, hexToRgb } from "./terrainPalette";

/* NEURO_3D_SCENE + NEURO_VOXEL_RENDERER (misión 2.2, fase 2).
   - Modo «cientifico»: superficie continua del DEM con curvas de nivel.
   - Modo «voxel»: columnas de bloques con UNA InstancedMesh (nunca miles de objetos sueltos).
   Ambos usan la misma malla, la misma escala horizontal y las mismas coordenadas: el vóxel solo cambia la
   apariencia. La física (fases 5+) usa el DEM del servidor a resolución completa, no esta malla visual.
   Render bajo demanda: sin bucle continuo (el equipo de 4 GB dibuja por software). */

export type SimMode = "cientifico" | "voxel";
export interface PickedPoint { lon: number; lat: number; col: number; row: number; elevation: number }

interface Props {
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

export default function SimScene3D({ mesh, mode, exaggeration, showContours, contourInterval, maxVoxels, picked, onPick }: Props) {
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
      renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: "low-power" });
    } catch {
      setError("Este navegador no pudo iniciar WebGL: el simulador 3D no está disponible en este equipo.");
      return;
    }
    renderer.setPixelRatio(1);
    renderer.setClearColor(0xcfdce8);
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

  if (error) return <div className="notice notice-danger" role="alert">{error}</div>;
  return (
    <div>
      <div ref={host} style={{ width: "100%", height: 520, borderRadius: 12, overflow: "hidden", touchAction: "none" }}
        aria-label="Simulador 3D: arrastre para rotar, rueda para acercar, clic para elegir el punto de inicio" />
      <p className="small muted" style={{ margin: "6px 0 0" }}>{info}</p>
    </div>
  );
}

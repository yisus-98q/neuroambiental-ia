/* Esfera 3D del asistente (Three.js). Cristal con efecto fresnel + núcleo de energía + partículas + luz que se mueve.
   El aspecto sale de `LOOKS[state]` (sphereStates.ts) y se suaviza entre estados; `levelRef` (0–1) es el nivel de
   sonido REAL (micrófono al escuchar, pulsos de palabra al hablar). Sin sombras ni texturas: barata para equipos modestos.
   Con «reducir movimiento» no hay bucle de animación: se dibuja un fotograma por cambio de estado. */
import { useEffect, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { approach, LOOKS, type Look, type SphereState } from "./sphereStates";

const N_PARTICLES = 180;

const VERT = `
varying vec3 vN; varying vec3 vV; varying vec3 vP;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vN = normalize(normalMatrix * normal); vV = normalize(-mv.xyz); vP = position;
  gl_Position = projectionMatrix * mv;
}`;
const FRAG = `
uniform float uTime; uniform vec3 uColor; uniform float uGlow; uniform vec3 uLight;
varying vec3 vN; varying vec3 vV; varying vec3 vP;
void main() {
  vec3 n = normalize(vN); vec3 v = normalize(vV);
  float fres = pow(1.0 - max(dot(n, v), 0.0), 2.2);
  float spec = pow(max(dot(reflect(-normalize(uLight), n), v), 0.0), 36.0);
  float band = 0.5 + 0.5 * sin(vP.y * 7.0 + uTime * 1.3 + sin(vP.x * 5.0 + uTime));
  vec3 col = uColor * (0.22 + 0.60 * fres * uGlow) + uColor * band * 0.10 * uGlow + vec3(1.0) * spec * 0.9;
  float alpha = clamp(0.10 + fres * 0.70 * uGlow + band * 0.05 + spec * 0.6, 0.0, 0.95);
  gl_FragColor = vec4(col, alpha);
}`;

const CORE_FRAG = `
uniform vec3 uColor; uniform float uOpacity;
varying vec3 vN; varying vec3 vV; varying vec3 vP;
void main() {
  float d = pow(max(dot(normalize(vN), normalize(vV)), 0.0), 1.6);
  gl_FragColor = vec4(uColor * (0.55 + 0.9 * d), d * 0.8 * uOpacity);
}`;

export interface Sphere3DProps { state: SphereState; size: number; levelRef?: MutableRefObject<number>; reduced: boolean }

export default function Sphere3D({ state, size, levelRef, reduced }: Sphere3DProps) {
  const host = useRef<HTMLDivElement>(null);
  const stateRef = useRef(state);
  const kick = useRef<() => void>(() => {});
  stateRef.current = state;
  useEffect(() => { kick.current(); }, [state]);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" });
    } catch { return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setSize(size, size, false);
    renderer.domElement.style.cssText = "width:100%;height:100%;display:block";
    el.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 20);
    camera.position.z = 4.3;
    const group = new THREE.Group();
    scene.add(group);

    const shellMat = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false,
      uniforms: { uTime: { value: 0 }, uColor: { value: new THREE.Color() }, uGlow: { value: 0.5 }, uLight: { value: new THREE.Vector3(0.6, 0.7, 1) } },
    });
    const shellGeo = new THREE.SphereGeometry(1, 48, 36);
    group.add(new THREE.Mesh(shellGeo, shellMat));

    const coreMat = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: CORE_FRAG, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uColor: { value: new THREE.Color() }, uOpacity: { value: 0.8 } },
    });
    const coreGeo = new THREE.SphereGeometry(0.38, 24, 18);
    const core = new THREE.Mesh(coreGeo, coreMat);
    group.add(core);

    const pos = new Float32Array(N_PARTICLES * 3);
    for (let i = 0; i < N_PARTICLES; i++) {   // posiciones fijas y reproducibles (sin Math.random): una rejilla espiral
      const k = (i + 0.5) / N_PARTICLES, phi = Math.acos(1 - 2 * k), th = Math.PI * (1 + Math.sqrt(5)) * i;
      const r = 0.52 + 0.36 * ((i * 37) % 100) / 100;
      pos.set([r * Math.sin(phi) * Math.cos(th), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(th)], i * 3);
    }
    const partGeo = new THREE.BufferGeometry();
    partGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    const partMat = new THREE.PointsMaterial({ size: 0.04, transparent: true, opacity: 0.9, depthWrite: false, blending: THREE.AdditiveBlending });
    const points = new THREE.Points(partGeo, partMat);
    group.add(points);

    const cur: Look = { ...LOOKS[stateRef.current], color: [...LOOKS[stateRef.current].color] };
    const col = new THREE.Color();
    let t = 0, last = performance.now(), raf = 0, visible = true;

    const update = (dt: number) => {
      const target = LOOKS[stateRef.current];
      for (let i = 0; i < 3; i++) cur.color[i] = approach(cur.color[i], target.color[i], dt);
      cur.glow = approach(cur.glow, target.glow, dt); cur.speed = approach(cur.speed, target.speed, dt);
      cur.particles = approach(cur.particles, target.particles, dt); cur.pulse = approach(cur.pulse, target.pulse, dt);
      cur.float = approach(cur.float, target.float, dt);
      col.setRGB(cur.color[0], cur.color[1], cur.color[2]);
      shellMat.uniforms.uColor.value.copy(col); shellMat.uniforms.uGlow.value = cur.glow; shellMat.uniforms.uTime.value = t;
      shellMat.uniforms.uLight.value.set(Math.cos(t * 0.6) * 0.9, 0.7, Math.sin(t * 0.6) * 0.9 + 0.9);
      coreMat.uniforms.uColor.value.copy(col); coreMat.uniforms.uOpacity.value = 0.55 + 0.45 * cur.glow;
      partMat.color.copy(col); partGeo.setDrawRange(0, Math.max(1, Math.round(N_PARTICLES * cur.particles)));
      const lvl = Math.min(1, Math.max(0, levelRef?.current ?? 0));
      const s = 1 + cur.pulse * (0.05 * Math.sin(t * 4.2) + 0.12 * lvl);
      group.scale.setScalar(s);
      core.scale.setScalar(1 + cur.pulse * 0.5 * lvl);
      const shake = stateRef.current === "ERROR" && !reduced ? Math.sin(t * 45) * 0.018 : 0;
      group.position.set(shake, Math.sin(t * 0.9) * 0.05 * cur.float, 0);
      group.rotation.y = t * 0.25 * cur.speed; points.rotation.x = t * 0.18 * cur.speed;
    };
    const draw = () => renderer.render(scene, camera);
    const frame = (now: number) => {
      raf = 0;
      const dt = Math.min(0.1, (now - last) / 1000); last = now; t += dt;
      update(dt); draw();
      if (!reduced && visible && !document.hidden) raf = requestAnimationFrame(frame);
    };
    const start = () => { if (!raf) { last = performance.now(); raf = requestAnimationFrame(frame); } };
    kick.current = () => { if (reduced) { update(5); draw(); } else start(); };

    const onVis = () => { if (!document.hidden && visible && !reduced) start(); };
    document.addEventListener("visibilitychange", onVis);
    const io = typeof IntersectionObserver !== "undefined" ? new IntersectionObserver(([e]) => { visible = e.isIntersecting; if (visible && !reduced) start(); }) : null;
    io?.observe(el);
    kick.current();

    return () => {
      kick.current = () => {};
      if (raf) cancelAnimationFrame(raf);
      document.removeEventListener("visibilitychange", onVis); io?.disconnect();
      shellGeo.dispose(); shellMat.dispose(); coreGeo.dispose(); coreMat.dispose(); partGeo.dispose(); partMat.dispose();
      renderer.dispose(); renderer.forceContextLoss(); renderer.domElement.remove();
    };
  }, [size, reduced, levelRef]);

  return <div ref={host} style={{ width: size, height: size }} />;
}

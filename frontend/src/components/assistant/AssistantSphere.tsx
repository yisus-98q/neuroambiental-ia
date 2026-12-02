/* Envoltura de la esfera: elige 3D real o la esfera CSS de respaldo, y la hace accesible (clic y teclado).
   Respaldo CSS si: no hay WebGL, el modo rendimiento de la app está activo, o no se pudo cargar Three.js. */
import { lazy, Suspense, useEffect, useState, type KeyboardEvent, type MutableRefObject } from "react";
import { VoiceSphere } from "../VoiceSphere";
import { cssFallbackState, STATE_LABEL, type SphereState } from "./sphereStates";

const Sphere3D = lazy(() => import("./Sphere3D"));

let webglOk: boolean | null = null;
export function hasWebGL(): boolean {
  if (webglOk === null) {
    try {
      const c = document.createElement("canvas");
      webglOk = !!(c.getContext("webgl2") || c.getContext("webgl"));
    } catch { webglOk = false; }
  }
  return webglOk;
}

function usePrefersReducedMotion(): boolean {
  const [r, setR] = useState(() => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches);
  useEffect(() => {
    if (typeof matchMedia === "undefined") return;
    const m = matchMedia("(prefers-reduced-motion: reduce)");
    const on = () => setR(m.matches);
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return r;
}

export interface AssistantSphereProps {
  state: SphereState; size: number; levelRef?: MutableRefObject<number>;
  onActivate?: () => void;        // si existe, la esfera es un botón (clic, Enter o Espacio)
  title?: string;
}

export function AssistantSphere({ state, size, levelRef, onActivate, title }: AssistantSphereProps) {
  const reduced = usePrefersReducedMotion();
  const [gl] = useState(() => hasWebGL() && document.documentElement.dataset.perf !== "on");
  const css = <VoiceSphere state={cssFallbackState(state)} size={size} />;
  const key = (e: KeyboardEvent) => { if (onActivate && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onActivate(); } };
  return (
    <div className={`asphere${onActivate ? " interactive" : ""}`} style={{ width: size, height: size }}
      {...(onActivate ? { role: "button", tabIndex: 0, onClick: onActivate, onKeyDown: key, "aria-label": `${title ?? "Asistente"}: ${STATE_LABEL[state]}` }
        : { "aria-hidden": true })}>
      {gl ? <Suspense fallback={css}><Sphere3D state={state} size={size} levelRef={levelRef} reduced={reduced} /></Suspense> : css}
    </div>
  );
}

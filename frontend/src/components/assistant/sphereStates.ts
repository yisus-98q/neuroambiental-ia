/* Estados de la esfera del asistente: lógica pura, sin React ni Three.js (se prueba con node --test).
   La esfera NO elige su aspecto: lo deriva de señales reales del asistente (fase del ciclo, si hay una acción
   autorizada ejecutándose, cuánto lleva esperando al servidor y el último resultado). */

export type SphereState = "IDLE" | "LISTENING" | "PROCESSING" | "THINKING" | "EXECUTING" | "SPEAKING"
  | "SUCCESS" | "ERROR" | "INTERRUPTED" | "CONFIRMING";   // CONFIRMING: extra, el agente espera el «sí/no» del usuario

export type Phase = "inactivo" | "escuchando" | "procesando" | "respondiendo" | "confirmar";
export type Outcome = "ok" | "error" | "interrumpido" | null;

export interface Signals {
  phase: Phase;
  executing: boolean;     // una acción confirmada por el usuario se está ejecutando en el servidor
  waitingMs: number;      // tiempo real que lleva la solicitud en el servidor
  outcome: Outcome;       // resultado reciente (transitorio: lo borra el componente tras unos segundos)
}

/** Si la solicitud tarda más de esto, el servidor está consultando modelos o ejecutando algo largo. */
export const THINKING_AFTER_MS = 1500;
/** Duración visible de los resultados transitorios. */
export const OUTCOME_MS: Record<Exclude<Outcome, null>, number> = { ok: 1800, error: 3500, interrumpido: 1800 };

export function deriveSphereState(s: Signals): SphereState {
  if (s.outcome === "error") return "ERROR";
  if (s.outcome === "interrumpido") return "INTERRUPTED";
  if (s.phase === "escuchando") return "LISTENING";
  if (s.phase === "respondiendo") return "SPEAKING";
  if (s.phase === "confirmar") return "CONFIRMING";
  if (s.phase === "procesando") {
    if (s.executing) return "EXECUTING";
    return s.waitingMs >= THINKING_AFTER_MS ? "THINKING" : "PROCESSING";
  }
  return s.outcome === "ok" ? "SUCCESS" : "IDLE";
}

/** Aspecto de cada estado (color RGB 0–1, brillo, velocidad, partículas, pulso, flotación). */
export interface Look { color: [number, number, number]; glow: number; speed: number; particles: number; pulse: number; float: number }
export const LOOKS: Record<SphereState, Look> = {
  IDLE:        { color: [0.35, 0.88, 0.60], glow: 0.55, speed: 0.35, particles: 0.35, pulse: 0.0,  float: 1.0 },
  LISTENING:   { color: [0.30, 0.85, 0.95], glow: 0.95, speed: 0.9,  particles: 0.7,  pulse: 0.45, float: 0.6 },
  PROCESSING:  { color: [0.55, 0.90, 0.55], glow: 0.80, speed: 1.8,  particles: 0.8,  pulse: 0.0,  float: 0.5 },
  THINKING:    { color: [0.62, 0.62, 0.98], glow: 0.90, speed: 2.4,  particles: 1.0,  pulse: 0.15, float: 0.4 },
  EXECUTING:   { color: [0.98, 0.72, 0.28], glow: 1.00, speed: 3.0,  particles: 1.0,  pulse: 0.25, float: 0.3 },
  SPEAKING:    { color: [0.40, 0.95, 0.70], glow: 1.00, speed: 1.1,  particles: 0.8,  pulse: 0.55, float: 0.7 },
  SUCCESS:     { color: [0.45, 1.00, 0.55], glow: 1.10, speed: 0.6,  particles: 0.9,  pulse: 0.2,  float: 0.9 },
  ERROR:       { color: [0.98, 0.35, 0.35], glow: 0.95, speed: 0.5,  particles: 0.25, pulse: 0.1,  float: 0.2 },
  INTERRUPTED: { color: [0.75, 0.75, 0.78], glow: 0.40, speed: 0.2,  particles: 0.15, pulse: 0.0,  float: 0.3 },
  CONFIRMING:  { color: [0.98, 0.80, 0.30], glow: 0.85, speed: 0.7,  particles: 0.5,  pulse: 0.3,  float: 0.6 },
};

export const STATE_LABEL: Record<SphereState, string> = {
  IDLE: "Listo", LISTENING: "Escuchando…", PROCESSING: "Interpretando…", THINKING: "Consultando modelos…",
  EXECUTING: "Ejecutando acción autorizada…", SPEAKING: "Respondiendo…", SUCCESS: "Listo: se completó",
  ERROR: "Ocurrió un problema", INTERRUPTED: "Interrumpido", CONFIRMING: "Esperando su confirmación",
};

/** Equivalente para la esfera CSS de respaldo (equipos sin WebGL o con «reducir movimiento»). */
export function cssFallbackState(s: SphereState): "inactivo" | "escuchando" | "procesando" | "respondiendo" | "confirmar" {
  switch (s) {
    case "LISTENING": return "escuchando";
    case "PROCESSING": case "THINKING": case "EXECUTING": return "procesando";
    case "SPEAKING": case "SUCCESS": return "respondiendo";
    case "CONFIRMING": case "ERROR": return "confirmar";
    default: return "inactivo";
  }
}

/** Suavizado exponencial hacia el objetivo (independiente de los fps). */
export function approach(current: number, target: number, dtSeconds: number, rate = 6): number {
  return current + (target - current) * (1 - Math.exp(-rate * Math.max(0, dtSeconds)));
}
